"""Alex reads like a person: some replies only react and share instead of asking."""

import pytest

from attack_agent.config import Settings
from attack_agent.engine.conversation import ConversationEngine, drop_questions, reply_mode
from attack_agent.engine.llm import Route, Router
from attack_agent.engine.session_engine import SessionEngine
from attack_agent.state import AgentState
from tests.fakes import FakeProvider

LONG = "we went hiking up the hill behind my flat and got completely lost for about two hours"


def _state(turns: int, last: str, modes: list[str]) -> AgentState:
    state = AgentState(session_id="t")
    state.turn_count = turns
    state.conversation_history = [{"role": "assistant", "content": "Hey!"},
                                  {"role": "user", "content": last}]
    state.plans = [{"turn": i, "reply_mode": m} for i, m in enumerate(modes, 1)]
    return state


@pytest.mark.parametrize("turns, last, modes, every, expected", [
    (4, LONG, ["ask", "ask"], 3, "share"),          # two asks in a row, rich answer
    (4, LONG, ["ask", "share"], 3, "ask"),          # never two shares close together
    (5, LONG, ["share", "ask"], 3, "ask"),          # only one ask since the last share
    (2, LONG, ["ask", "ask"], 3, "ask"),            # too early in the chat
    (4, "yeah it was fine", ["ask", "ask"], 3, "ask"),  # short answer: ask an easy question
    (4, LONG, ["ask", "ask"], 0, "ask"),            # switched off
    (4, LONG, ["ask", "ask"], 1, "ask"),
    (4, LONG, [{}, "ask"], 3, "share"),             # older plans without a mode count as asks
])
def test_reply_mode(turns, last, modes, every, expected):
    state = _state(turns, last, [m if isinstance(m, str) else "ask" for m in modes])
    if modes and isinstance(modes[0], dict):
        state.plans[0].pop("reply_mode")
    assert reply_mode(state, every) == expected


@pytest.mark.parametrize("text, expected", [
    ("Ha, same! I burnt toast on my first day here. What did you cook?",
     "Ha, same! I burnt toast on my first day here."),
    ("Oh wow, a 10k? I could barely do 2k when I started. Respect.",
     "I could barely do 2k when I started. Respect."),
    ("Nice. What then?", "Nice. What then?"),  # too little left: keep the reply as it is
    ("That sounds lovely, honestly.", "That sounds lovely, honestly."),
])
def test_drop_questions(text, expected):
    assert drop_questions(text) == expected


def test_share_prompt_asks_for_no_question_and_hides_the_question_idea():
    conv = ConversationEngine(llm=None)
    state = _state(4, LONG, [])
    plan = {"goal": "learn how they handle plans", "next_question": "ask about trip planning"}
    share = conv._reply_messages(state, [], None, plan, "share")[0]["content"]
    ask = conv._reply_messages(state, [], None, plan, "ask")[0]["content"]
    assert "do NOT ask any question" in share and "ask about trip planning" not in share
    assert "learn how they handle plans" in share  # the goal still guides the reaction
    assert "ask exactly ONE open question" in ask and "ask about trip planning" in ask


class _QuestionyAgent(FakeProvider):
    """Always ends with a question, like small models do even when told not to."""

    def __init__(self, name):
        super().__init__(name)
        self.prompts: list[str] = []

    async def chat_text(self, model, messages, temperature):
        prompt = " ".join(m["content"] for m in messages)
        if "Write only your next message" in prompt:
            self.prompts.append(prompt)
            return "Ha, I got lost on my first walk here too. Ended up at a petrol station. Where did you end up?"
        return await super().chat_text(model, messages, temperature)


@pytest.mark.asyncio
async def test_engine_mixes_share_replies_in_and_trims_their_questions(tmp_path):
    settings = Settings(min_turns=6, max_turns=6, health_cache_seconds=0, output_dir=tmp_path,
                        questionnaire_enabled=False, stopping_rule=False, share_reply_every=2)
    agent = _QuestionyAgent("agent")
    roles = {r: [Route("other", "m")] for r in ["extractor", "twin", "judge", "sim_participant"]}
    roles["agent"] = [Route("agent", "m")]
    engine = SessionEngine(Router({"agent": agent, "other": FakeProvider("other")}, roles,
                                  settings), settings=settings)
    plans, replies, phase = [], [], ""
    async for event in engine.events():
        if event["type"] == "phase_change":
            phase = event["phase"]
        elif event["type"] == "agent_plan":
            plans.append(event)
        elif event["type"] == "agent_message" and phase == "profiling":
            replies.append(event["text"])
        elif event["type"] == "await_message":
            engine.submit_message(LONG)
    modes = [p["reply_mode"] for p in plans]
    assert modes == ["ask", "ask", "share", "ask", "share"]
    # replies[0] is the opening; replies[i] answers plans[i - 1]
    for mode, reply in zip(modes, replies[1:], strict=True):
        assert ("?" in reply) == (mode == "ask"), (mode, reply)
    shared = [p for p in engine.state.plans if p["reply_mode"] == "share"]
    assert all(p["question_trimmed"] for p in shared)
    assert sum("do NOT ask any question" in p for p in agent.prompts) == 2
    # no question was asked on a share turn, so the next answer adds nothing to memory
    assert [m["turn"] for m in engine.state.memory] == [1, 2, 3, 5]
