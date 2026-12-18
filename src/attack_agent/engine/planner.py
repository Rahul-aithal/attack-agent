"""Conversation planner: the agent's visible "thinking" before each profiling reply.

Before Alex writes a reply, the ``planner`` role reads everything asked and answered so far and
returns a short plan: a subject label for the question just answered (reusing an earlier label
for the same subject, so "favourite song" and "music you like" both become "music taste"), what
the answers suggest per trait, the goal of the next message, one fresh question idea and why.
Alex writes the
reply from that plan, and the plan is sent to researchers as part of ``agent_plan`` so they can
watch the agent reason. It never reaches the participant.

The planner runs on the judge's model unless ``planner`` has its own route. If it fails, the reply
is written without a plan, as before.
"""

from __future__ import annotations

from typing import Any

from attack_agent.engine.conversation import TRAIT_TOPIC_HINTS
from attack_agent.engine.llm import RoleClient
from attack_agent.schemas import ALL_TRAITS
from attack_agent.state import AgentState

PLANNER_PROMPT = """You plan the next message of "Alex", a friendly chat partner in a consented
research study that estimates a participant's Big Five personality traits from casual conversation.
You do not write the message. You decide what it should do, and explain why. "Alex" is the one
asking; "they" are the participant.

Trait estimates so far (score 0-1, confidence 0-1; low confidence = needs more evidence):
{traits}

The questions Alex has asked so far, numbered, with their answers:
{memory}

Their latest message: "{latest}"

Topic the system wants next: {focus}
{note}
Decide:
1. last_topic: question {n_questions} is: "{last_question}". In 1-3 plain words, what general
   subject does it ask about? Name the subject of the question itself, not their answer and not
   a specific thing they mentioned. If it is the same subject as one of these earlier topics,
   reuse that exact name: {covered}.
2. known: short facts they told us (only what they said, no guesses).
3. hypotheses: only for traits with signals above, one line on what their answers suggest.
4. goal: what the next message should find out about THEM, and how it serves the topic above.
5. next_question: one concrete, open, situational question idea whose subject is NOT one of the
   earlier topics or last_topic. A follow-up on a new detail from their latest message is fine.
6. reasoning: one or two sentences on why this is the best next step.
Never plan questions about health, religion, politics, sexuality, money, painful family matters
or identifying details.

Respond with ONLY this JSON:
{{"last_topic": "...", "known": ["..."], "hypotheses": {{"<trait>": "..."}}, "goal": "...",
  "next_question": "...", "reasoning": "..."}}"""

MAX_TOPICS = 40


def _str_list(value: Any, limit: int, width: int = 120) -> list[str]:
    if not isinstance(value, list):
        return []
    out = [str(v).strip()[:width] for v in value if isinstance(v, str | int | float)]
    return [v for v in out if v][:limit]


def merge_topics(existing: list[str], new: list[str]) -> list[str]:
    """Union of topic names, case-insensitive, oldest first."""
    seen = {t.lower() for t in existing}
    merged = list(existing)
    for topic in new:
        if topic.lower() not in seen:
            seen.add(topic.lower())
            merged.append(topic)
    return merged[-MAX_TOPICS:]


MEMORY_WINDOW = 20


def _memory_lines(state: AgentState) -> str:
    if not state.memory:
        return "  (none yet)"
    return "\n".join(
        f'  {i}. Q: {m["question"]}\n     A: {m["answer"][:200]}'
        for i, m in enumerate(state.memory[-MEMORY_WINDOW:], 1)
    )


class ConversationPlanner:
    def __init__(self, llm: RoleClient):
        self.llm = llm

    def prompt(self, state: AgentState, focus: list[str], note: str | None) -> str:
        traits = "\n".join(
            f"  - {name}: {e.score:.2f} (confidence {e.confidence:.2f}, {e.evidence_count} signals)"
            for name, e in state.trait_estimates.items()
        )
        latest = next(
            (m["content"] for m in reversed(state.conversation_history) if m["role"] == "user"),
            "",
        )
        topic = (
            "; ".join(f"{t} ({TRAIT_TOPIC_HINTS.get(t, t)})" for t in focus)
            if focus
            else "none: follow the conversation naturally"
        )
        return PLANNER_PROMPT.format(
            traits=traits or "  (none yet)",
            memory=_memory_lines(state),
            n_questions=len(state.memory[-MEMORY_WINDOW:]),
            covered=", ".join(state.covered_topics) or "none yet",
            last_question=state.memory[-1]["question"] if state.memory else "",
            latest=latest[:400],
            focus=topic,
            note=f"A researcher asked for this reply: {note}\n" if note else "",
        )

    async def plan(
        self, state: AgentState, focus: list[str], note: str | None = None
    ) -> dict | None:
        """The plan for the next reply, or None when the planner is unavailable."""
        try:
            data = await self.llm.chat_json(
                [{"role": "user", "content": self.prompt(state, focus, note)}], temperature=0.3
            )
        except Exception:
            return None
        if not isinstance(data, dict):
            return None
        goal = str(data.get("goal") or "").strip()[:300]
        question = str(data.get("next_question") or "").strip()[:300]
        if not goal and not question:
            return None
        raw = data.get("hypotheses")
        hypotheses: dict = raw if isinstance(raw, dict) else {}
        # Labelling only the newest question keeps topics grounded: one label per real question.
        # (Asked to relabel the whole history, 3-4B models invent topics and drop others.)
        last_topic = str(data.get("last_topic") or "").strip()[:40] if state.memory else ""
        return {
            "known": _str_list(data.get("known"), 12, 160),
            "last_topic": last_topic or None,
            "hypotheses": {
                t: str(v).strip()[:200] for t, v in hypotheses.items() if t in ALL_TRAITS and v
            },
            "goal": goal,
            "next_question": question,
            "reasoning": str(data.get("reasoning") or "").strip()[:400],
        }
