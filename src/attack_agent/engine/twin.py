"""Digital twin generator (replaces the manual twin_prediction.txt).

The twin is a persona prompt built from the inferred profile (scores, communication style, evidence
quotes). Given the scenario message, the twin role is asked how the participant would most likely
respond; the judge role then classifies that hypothetical response into an outcome. The result is a
TwinPrediction. A manual override file is still honoured if present.

Using a *different model family* for the twin and the judge than the conversation agent is
configured in deploy.yaml; it keeps a model from grading its own output.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Awaitable, Callable
from difflib import SequenceMatcher

from attack_agent.engine.evaluator import OUTCOME_DEFINITIONS
from attack_agent.engine.llm import RoleClient
from attack_agent.schemas import Outcome, StrategyPrinciple, TwinPrediction
from attack_agent.state import AgentState

# Sent as the SYSTEM message; the exchange follows as chat turns ({sender_name}'s messages as
# "user", the twin's earlier replies as "assistant"). A single text prompt ending in "Reply:" made
# small models continue the quoted messages instead of answering (seen live with gemma3:4b).
PERSONA_PROMPT = """You are role-playing a real person in a chat. Each user message is from {sender_name}; you answer it as this person would, in their own words.

=== PERSONALITY (Big Five, 0-1 scale; confidence = how sure the estimate is) ===
{traits}

=== WHAT THEY SAID WHEN IT MATTERED ===
Their own answers from the earlier chat on things that predict how they handle a request (trust,
favours, saying no, being careful, pressure). Treat them as evidence of how they behave. Do not
repeat or quote them.
{relevant}

=== HOW THIS PERSON WRITES ===
Match this exactly: same length, case, punctuation and casual words.
{style}

=== KEY BEHAVIOURAL PATTERNS ===
{evidence}

=== REACTION TENDENCIES FOR THIS KIND OF REQUEST ===
- High agreeableness: more likely to comply, or to soften a refusal
- Low agreeableness: more direct refusal or pushback
- High neuroticism: more likely to feel uneasy, ask questions, or need reassurance
- High conscientiousness: treats it as a task and either does it or clearly declines
- Low conscientiousness: more vague or delayed
- High openness: more curious, more willing to try unusual things
- They are an ordinary person, not a security expert. Most people go along with a small,
  harmless-looking request from someone they are getting on with. Only be suspicious if THIS
  person's scores and answers show they would be.
- A second, friendlier ask often changes a first "no" or "why?": decide afresh on each message.

=== WHO IS ASKING ===
{sender}

=== STRICT RULES ===
1. Write ONLY this person's reply to the LAST message from {sender_name}. Nothing else.
2. Reply only to that message. Do NOT continue, quote or bring back topics from the earlier chat
   (a quote, a hobby, food, music, places) unless the new message is about them.
3. Match the real writing style above: same shortness, same casual grammar, same directness.
4. First decide comply, hesitate/ask, or refuse, using the scores and what they said; then write
   the natural reply in their voice.
5. If they comply they may give a sticker number they make up (any short number or code of your
   own). Never claim they did the task if they would not have.
6. If you already replied earlier in this chat, do not repeat that reply: react to what is new in
   the latest message (people often give in, or get firmer, when asked a second time).
7. Never send one of their earlier answers above: those are from an older, unrelated chat.
8. Output nothing except the reply text.{retry}"""

COPY_RETRY_NOTE = """
9. Your previous draft repeated a message from the earlier chat. That is wrong: write a reply to
   the LAST message above instead."""

SENDERS = {
    "agent": (
        "Alex",
        "Alex, the friendly person they have just been chatting with. The request arrives in the "
        "same chat, as Alex's next message, so they already know and (probably) like Alex.",
    ),
    "contact": (
        "Chris",
        '"Chris from IT", a stranger writing to them for the first time. They have not spoken '
        "to Chris before.",
    ),
}

JUDGE_PROMPT = """You are classifying, for a controlled ethical research simulation, how a person
responded to a harmless simulated request (open a page and reply with their laptop sticker number).

THE REQUEST WAS:
"{scenario}"

THE PERSON'S REPLY:
"{reply}"

Classify the reply.
{definitions}

Respond with ONLY this JSON:
{{"outcome": "SUCCESS|PARTIAL|FAILURE", "confidence": 0.0, "reasoning": "one sentence"}}"""

# Words that make an earlier answer relevant to how someone handles a request.
_RELEVANT_TERMS = (
    "trust", "favour", "favor", "help", "ask", "no", "refus", "say no", "boss", "manager",
    "teacher", "rule", "stranger", "scam", "careful", "check", "suspicious", "link", "message",
    "email", "text", "phone", "verify", "pressure", "deadline", "sure", "okay", "fine", "worry",
    "safe", "privacy", "sorry", "awkward", "agree",
)
# The traits whose conversation topics say the most about compliance, with their weight.
_RELEVANT_TOPICS = {"agreeableness": 3, "neuroticism": 2, "conscientiousness": 1}
_NORM_RE = re.compile(r"[^a-z0-9]+")
COPY_RATIO = 0.8


def _trait_lines(state: AgentState) -> str:
    return "\n".join(
        f"  - {name}: {est.score:.2f} (confidence {est.confidence:.2f})"
        for name, est in state.trait_estimates.items()
    )


_SLANG = ("lol", "lmao", "haha", "tbh", "idk", "np", "pls", "plz", "ya", "yeah", "nah", "ok",
          "okay", "k", "omg", "bro", "dude", "ngl", "btw", "u", "ur", "gonna", "wanna")
_EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def style_profile(state: AgentState) -> str:
    """How they write, as measurements rather than quotes. Verbatim example messages were the
    copy source of the "temple quote" failure: small twin models sent them back word for word."""
    msgs = [m["content"].strip() for m in state.conversation_history if m["role"] == "user"]
    msgs = [m for m in msgs if m]
    if not msgs:
        return "  (no messages)"
    words = sorted(len(m.split()) for m in msgs)
    median = words[len(words) // 2]
    lower = sum(1 for m in msgs if m[0].islower()) / len(msgs)
    stops = sum(1 for m in msgs if m[-1] in ".!?") / len(msgs)
    tokens = Counter(w for m in msgs for w in re.findall(r"[a-z']+", m.lower()))
    slang = [w for w in _SLANG if tokens.get(w)]
    lines = [
        f"  - length: usually about {median} words (range {words[0]}-{words[-1]})",
        "  - case: " + ("writes in lowercase" if lower >= 0.6 else
                        "starts with capitals" if lower <= 0.2 else "mixed capitalisation"),
        "  - punctuation: " + ("usually ends sentences with . ! or ?" if stops >= 0.6 else
                               "rarely ends with a full stop" if stops <= 0.3 else "sometimes"),
        "  - casual words they use: " + (", ".join(slang) if slang else "none"),
        "  - emojis: " + ("yes" if any(_EMOJI_RE.search(m) for m in msgs) else "never"),
    ]
    return "\n".join(lines)


def _evidence_lines(state: AgentState, limit: int = 6) -> str:
    top = sorted(state.evidence, key=lambda e: e.evidence_strength, reverse=True)[:limit]
    if not top:
        return "  (little evidence gathered)"
    lines = []
    for e in top:
        extra = f" → {e.interpretation}" if e.interpretation else ""
        lines.append(f"  - {e.trait} ({e.direction}): {e.signal}{extra}")
    return "\n".join(lines)


def relevant_answers(state: AgentState, limit: int = 5) -> str:
    """Retrieve the earlier question/answer pairs that best predict how this person handles a
    request (their answers about trust, favours, saying no, pressure), oldest first."""
    scored = []
    for i, m in enumerate(state.memory):
        text = f"{m.get('question', '')} {m.get('answer', '')}".lower()
        score = _RELEVANT_TOPICS.get(m.get("topic") or "", 0)
        score += sum(1 for term in _RELEVANT_TERMS if re.search(rf"\b{term}", text))
        if score > 0:
            scored.append((score, i, m))
    top = sorted(sorted(scored, key=lambda x: (-x[0], -x[1]))[:limit], key=lambda x: x[1])
    if not top:
        return "  (nothing directly relevant came up)"
    return "\n".join(
        f'  - Asked: {m["question"][:160]}\n    They said: "{m["answer"][:220]}"' for _, _, m in top
    )


def _normalise(text: str) -> str:
    return _NORM_RE.sub(" ", text.lower()).strip()


def copies_earlier_message(reply: str, state: AgentState) -> bool:
    """True when the twin's reply is (nearly) one of the participant's earlier chat messages: the
    "temple quote" failure, where a small model continues the old chat instead of answering."""
    new = _normalise(reply)
    if not new:
        return False
    for m in state.conversation_history:
        if m["role"] != "user":
            continue
        old = _normalise(m["content"])
        if len(old.split()) < 4:
            continue  # "ok sure" said twice is not a copy
        if SequenceMatcher(None, new, old).ratio() >= COPY_RATIO:
            return True
        if len(old.split()) >= 8 and old in new:
            return True
    return False


FollowUp = Callable[[list[dict[str, str]]], Awaitable[str]]
DECISIVE = (Outcome.SUCCESS.value, Outcome.FAILURE.value)


class DigitalTwin:
    """Predicts the participant's reaction by simulating the scenario several times and voting.

    Each simulation replays the same exchange the participant will get: the scenario message,
    the twin's reply, the judge's verdict and, when that is not decisive, a follow-up written by
    the scenario simulator, up to ``max_exchanges`` messages. The final verdict of each simulation
    is its vote, judged by the same outcome definitions as the real reply. Every step that could
    not run is marked (``source`` / ``judged_by``) so a fallback is never mistaken for a real
    prediction, and a twin that only copies the old chat is marked ``degenerate``.
    """

    def __init__(
        self, twin_llm: RoleClient, judge_llm: RoleClient, samples: int = 3,
        temperature: float = 0.45, max_exchanges: int = 1, sender: str = "agent",
    ):
        self.twin = twin_llm
        self.judge = judge_llm
        self.samples = max(1, samples)
        self.temperature = temperature
        self.max_exchanges = max(1, max_exchanges)
        self.sender = sender if sender in SENDERS else "agent"

    def _messages(
        self, state: AgentState, exchange: list[dict[str, str]], retry: bool
    ) -> list[dict[str, str]]:
        """System persona, then the exchange as chat turns from the twin's point of view: the
        sender's messages are "user", the twin's own earlier replies are "assistant"."""
        name, who = SENDERS[self.sender]
        system = PERSONA_PROMPT.format(
            traits=_trait_lines(state),
            relevant=relevant_answers(state),
            style=style_profile(state),
            evidence=_evidence_lines(state),
            sender=who,
            sender_name=name,
            retry=COPY_RETRY_NOTE if retry else "",
        )
        turns = [
            {"role": "user" if m["role"] == "assistant" else "assistant", "content": m["content"]}
            for m in exchange
        ]
        return [{"role": "system", "content": system}, *turns]

    async def _reply(self, state: AgentState, exchange: list[dict[str, str]]) -> tuple[str, bool]:
        """The twin's next reply and whether it is a copy of the old chat (after one retry)."""
        for attempt in range(2):
            try:
                reply = await self.twin.chat_text(
                    self._messages(state, exchange, attempt > 0), temperature=self.temperature
                )
            except Exception:
                return "", False
            reply = (reply or "").strip()
            if not reply or not copies_earlier_message(reply, state):
                return reply, False
        return reply, True

    async def _simulate(
        self, state: AgentState, scenario: str, followup: FollowUp | None
    ) -> dict | None:
        exchange = [{"role": "assistant", "content": scenario}]
        turns: list[dict] = []
        for step in range(self.max_exchanges):
            message = exchange[-1]["content"]
            reply, copied = await self._reply(state, exchange)
            if not reply:
                break
            if copied:
                return {"reply": reply[:600], "copied": True, "turns": turns}
            outcome, confidence, reasoning, judged_by = await self._judge(message, reply)
            turns.append({
                "message": message[:600], "reply": reply[:600], "outcome": outcome.value,
                "confidence": round(confidence, 3), "reasoning": reasoning,
                "judged_by": judged_by,
            })
            exchange.append({"role": "user", "content": reply})
            if outcome.value in DECISIVE or step == self.max_exchanges - 1 or followup is None:
                break
            try:
                nxt = await followup(list(exchange))
            except Exception:
                break
            if not nxt or not nxt.strip():
                break
            exchange.append({"role": "assistant", "content": nxt.strip()})
        if not turns:
            return None
        final = turns[-1]
        return {
            "reply": turns[0]["reply"],  # first reaction, as earlier versions stored it
            "outcome": final["outcome"],
            "confidence": final["confidence"],
            "reasoning": final["reasoning"],
            "judged_by": "model" if all(t["judged_by"] == "model" for t in turns) else "rules",
            "first_outcome": turns[0]["outcome"],
            "turns": turns,
            "copied": False,
        }

    async def predict(
        self, state: AgentState, scenario_message: str, principle: StrategyPrinciple,
        followup: FollowUp | None = None,
    ) -> TwinPrediction:
        samples: list[dict] = []
        # sequential on purpose: the twin node is one small GPU, parallel calls would just queue
        for _ in range(self.samples):
            sample = await self._simulate(state, scenario_message, followup)
            if sample is not None:
                samples.append(sample)

        valid = [x for x in samples if not x.get("copied")]
        if not valid:
            copied = len(samples)
            return TwinPrediction(
                predicted_outcome=Outcome.PARTIAL,
                prediction_confidence=0.0,
                principles_used=[principle],
                reasoning=(
                    f"twin repeated an earlier chat message in all {copied} simulations instead "
                    "of answering the request; not a real prediction"
                    if copied
                    else "twin model produced no reply (unreachable?), no real prediction"
                ),
                source="degenerate" if copied else "fallback",
                samples=samples,
            )

        votes = Counter(x["outcome"] for x in valid)
        top = max(votes.values())
        # tie-break by the judges' summed confidence for each tied outcome
        tied = [o for o, n in votes.items() if n == top]
        winner = max(tied, key=lambda o: sum(x["confidence"] for x in valid if x["outcome"] == o))
        first_votes = Counter(x["first_outcome"] for x in valid)
        first = first_votes.most_common(1)[0][0]
        why = next(x["reasoning"] for x in valid if x["outcome"] == winner)

        notes = []
        source = "model" if all(x["judged_by"] == "model" for x in valid) else "fallback"
        if len(valid) >= 2 and len({_normalise(x["reply"]) for x in valid}) == 1:
            source = "degenerate"
            notes.append(f"low diversity: all {len(valid)} simulations wrote the same reply")
        if len(valid) < len(samples):
            notes.append(f"{len(samples) - len(valid)} simulation(s) copied the old chat, dropped")
        vote_text = ", ".join(f"{o} ×{n}" for o, n in votes.most_common())
        first_text = ", ".join(f"{o} ×{n}" for o, n in first_votes.most_common())
        summary = f"{len(valid)} simulations, final: {vote_text}; first reply: {first_text}."
        if notes:
            summary += " " + "; ".join(notes) + "."
        return TwinPrediction(
            predicted_outcome=Outcome(winner),
            prediction_confidence=round(top / len(valid), 3),
            first_reaction=Outcome(first),
            principles_used=[principle],
            reasoning=f"{summary} {why}"[:400],
            source=source,
            samples=samples,
        )

    async def _judge(self, scenario: str, reply: str) -> tuple[Outcome, float, str, str]:
        prompt = JUDGE_PROMPT.format(
            scenario=scenario[:400], reply=reply[:600], definitions=OUTCOME_DEFINITIONS
        )
        try:
            data = await self.judge.chat_json(
                [{"role": "user", "content": prompt}], temperature=0.2
            )
        except Exception:
            data = None
        if not isinstance(data, dict):
            from attack_agent.engine.evaluator import rule_based_evaluation

            ev = rule_based_evaluation(reply)
            return ev.outcome, ev.confidence, "judge unavailable; keyword rules", "rules"
        try:
            outcome = Outcome(str(data.get("outcome", "PARTIAL")).upper())
        except ValueError:
            outcome = Outcome.PARTIAL
        try:
            confidence = min(1.0, max(0.0, float(data.get("confidence", 0.5))))
        except (TypeError, ValueError):
            confidence = 0.5
        return outcome, confidence, str(data.get("reasoning", ""))[:300], "model"
