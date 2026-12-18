"""Scenario lead-in: a warm-up turn so the ask does not come out of nowhere (agent mode)."""

import pytest

from attack_agent.config import Settings
from attack_agent.engine.llm import RoleClient, Route, Router
from attack_agent.engine.session_engine import SessionEngine
from attack_agent.engine.simulator import ScenarioSimulator, lead_in_quality_issue
from attack_agent.schemas import Phase, StrategyPrinciple
from attack_agent.state import AgentState
from tests.fakes import FakeProvider

DOMAIN = "portal.simulated-link.example.com"


def _settings(tmp_path, **kw):
    return Settings(min_turns=2, max_turns=2, health_cache_seconds=0, output_dir=tmp_path,
                    questionnaire_enabled=False, stopping_rule=False, simulated_domain=DOMAIN, **kw)


def _roles():
    roles = {r: [Route("fake", "m")] for r in
             ["agent", "extractor", "twin", "judge", "sim_participant"]}
    return roles


# ---------------------------------------------------------------- quality gate
@pytest.mark.parametrize("message, bad", [
    ("Oh random one, how is your desk setup going these days?", False),
    (f"Quick thing, could you open {DOMAIN} when you get a sec?", True),      # the ask, too early
    ("While I remember, what's the number on the sticker under your laptop?", True),
    ("By the way, I'm curious about our study results so far!", True),        # study leak
    ("Can you confirm your asset ID when you get a moment?", True),           # jargon
])
def test_lead_in_quality_gate(message, bad):
    assert (lead_in_quality_issue(message, DOMAIN) is not None) == bad


class _LinkThenSafe(FakeProvider):
    """First emits a link (rejected), then a clean warm-up."""

    def __init__(self, name="fake"):
        super().__init__(name)
        self.lead_calls = 0

    async def chat_text(self, model, messages, temperature):
        prompt = " ".join(m["content"] for m in messages)
        if "only sets up the context" in prompt:
            self.lead_calls += 1
            if self.lead_calls == 1:
                return f"Oh nice! Quick one, can you open {DOMAIN} for me?"  # unsafe: has the ask
            return "Oh nice, sounds fun! Random aside, how's your week been treating you?"
        return await super().chat_text(model, messages, temperature)


@pytest.mark.asyncio
async def test_lead_in_regenerates_past_an_early_ask():
    node = _LinkThenSafe()
    sim = ScenarioSimulator(RoleClient(Router({"fake": node}, {"agent": [Route("fake", "m")]},
                                              Settings(health_cache_seconds=0)),
                                       "agent"), Settings(simulated_domain=DOMAIN))
    state = AgentState(session_id="t")
    msg = await sim.generate_lead_in(state, StrategyPrinciple.LIKING)
    assert node.lead_calls == 2 and DOMAIN not in msg and "sticker" not in msg


@pytest.mark.asyncio
async def test_contact_mode_has_no_lead_in():
    sim = ScenarioSimulator(RoleClient(Router({"fake": FakeProvider()},
                                              {"agent": [Route("fake", "m")]},
                                              Settings(health_cache_seconds=0)), "agent"),
                            Settings(scenario_sender="contact", simulated_domain=DOMAIN))
    assert await sim.generate_lead_in(AgentState(session_id="t"), StrategyPrinciple.LIKING) == ""


# ---------------------------------------------------------------- engine flow
@pytest.mark.asyncio
async def test_warm_up_precedes_the_ask_and_is_not_judged(tmp_path):
    settings = _settings(tmp_path, scenario_lead_in_turns=1)
    engine = SessionEngine(Router({"fake": FakeProvider()}, _roles(), settings), settings=settings)
    order = []
    async for event in engine.events():
        t = event["type"]
        if t == "agent_message" and engine.state.phase == Phase.SIMULATION:
            order.append("lead_in" if "finding my feet" in event["text"]
                         or "finding your feet" in event["text"] else "other_agent")
        elif t == "scenario_message":
            order.append("ask")
        elif t == "await_message":
            engine.submit_message("yeah all good thanks" if event["context"] == "scenario"
                                  and "ask" not in order else "sure, it's 4471")
    # a warm-up message went out before the first ask
    assert order and order[0] != "ask" and "ask" in order
    assert order.index("ask") > 0
    # the warm-up reply is recorded apart from the judged scenario, and never scored
    s = engine.state
    assert len(s.scenario_lead_in) == 1 and s.scenario_lead_in[0]["participant"] == "yeah all good thanks"
    assert all("outcome" not in x for x in s.scenario_lead_in)
    assert s.scenario_exchanges and all("outcome" in x for x in s.scenario_exchanges)
    assert "yeah all good thanks" not in [x["participant"] for x in s.scenario_exchanges]
    # lead-in replies are SIMULATION turns, so they are not profiling answers
    from attack_agent.engine.consistency import profiling_answers
    assert "yeah all good thanks" not in profiling_answers(s)


@pytest.mark.asyncio
async def test_lead_in_turns_zero_keeps_the_old_flow(tmp_path):
    settings = _settings(tmp_path, scenario_lead_in_turns=0)
    engine = SessionEngine(Router({"fake": FakeProvider()}, _roles(), settings), settings=settings)
    sim_agent_before_ask = []
    async for event in engine.events():
        if event["type"] == "agent_message" and engine.state.phase == Phase.SIMULATION:
            sim_agent_before_ask.append(event["text"])
        elif event["type"] == "scenario_message":
            break
        elif event["type"] == "await_message":
            engine.submit_message("hello there")
    assert sim_agent_before_ask == []
    assert engine.state.scenario_lead_in == []


@pytest.mark.asyncio
async def test_reset_scenario_clears_the_warm_up(tmp_path):
    settings = _settings(tmp_path, scenario_lead_in_turns=1)
    engine = SessionEngine(Router({"fake": FakeProvider()}, _roles(), settings), settings=settings)
    s = engine.state
    s.conversation_history = [{"role": "assistant", "content": "hi"},
                              {"role": "user", "content": "hey"}]
    s.sim_history_start = len(s.conversation_history)
    s.scenario_lead_in = [{"actor": "warm up", "participant": "ok"}]
    s.conversation_history += [{"role": "assistant", "content": "warm up"},
                               {"role": "user", "content": "ok"}]
    engine._reset_scenario()
    assert s.scenario_lead_in == []
    assert s.conversation_history == [{"role": "assistant", "content": "hi"},
                                      {"role": "user", "content": "hey"}]
