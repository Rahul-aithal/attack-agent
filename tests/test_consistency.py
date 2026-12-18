"""Consistency flags: grounded in the participant's own words, researcher-only, never verdicts."""

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from attack_agent.config import Settings
from attack_agent.engine import consistency
from attack_agent.engine.llm import Route, Router
from attack_agent.engine.session_engine import SessionEngine
from attack_agent.schemas import BehavioralEvidence, Outcome
from attack_agent.state import AgentState
from tests.fakes import FakeProvider


def _state(*answers: str) -> AgentState:
    state = AgentState(session_id="t")
    state.init_traits()
    for a in answers:
        state.conversation_history += [
            {"role": "assistant", "content": "What about you?"},
            {"role": "user", "content": a},
        ]
    state.turn_count = len(answers)
    return state


# ---------------------------------------------------------------- contradictions
def test_contradiction_kept_only_when_both_quotes_are_in_the_chat():
    state = _state("Honestly I always plan ahead, lists for everything.", "went to the beach",
                   "Nah, I never plan anything, I just wing it!")
    raw = [
        {"earlier": "i always plan ahead", "latest": "I never plan anything.", "note": "plans"},
        {"earlier": "I love spreadsheets", "latest": "I never plan anything", "note": "invented"},
        # the "latest" quote must come from the newest message, not an older one
        {"earlier": "I always plan ahead", "latest": "went to the beach", "note": "wrong turn"},
    ]
    answers = consistency.profiling_answers(state)
    flags, dropped = consistency.contradiction_flags(raw, answers)
    assert dropped == 2
    assert len(flags) == 1
    flag = flags[0]
    assert flag["kind"] == "contradiction" and flag["turn"] == 3
    assert [e["label"] for e in flag["evidence"]] == ["turn 1", "turn 3"]
    assert flag["evidence"][0]["quote"] == "i always plan ahead"

    consistency.add_flags(state, flags)
    again, _ = consistency.contradiction_flags(raw[:1], answers, state.consistency_flags)
    assert again == []  # the same pair is not flagged twice


def test_single_word_quotes_are_not_evidence():
    flags, dropped = consistency.contradiction_flags(
        [{"earlier": "yes", "latest": "no", "note": ""}], ["yes", "no"])
    assert flags == [] and dropped == 1


class _ScriptedLLM:
    """Stands in for a RoleClient: answers the finder and the verifier from a script."""

    def __init__(self, found: list[dict], label: str = "contradiction", fail: bool = False):
        self.found, self.label, self.fail, self.prompts = found, label, fail, []

    async def chat_json(self, messages, temperature=0.0):
        prompt = messages[0]["content"]
        self.prompts.append(prompt)
        if self.fail:
            raise RuntimeError("down")
        if "Pick the one label" in prompt:
            return {"label": self.label}
        return {"contradictions": self.found}


ANSWERS = ["I love meeting new people at parties.", "I work in accounting.",
           "I like a quiet night in sometimes too, with a book."]
PAIR = {"earlier": "I love meeting new people at parties",
        "latest": "I like a quiet night in sometimes", "note": "social vs quiet"}


@pytest.mark.asyncio
async def test_checker_keeps_only_verified_pairs():
    # small models flag related-but-compatible pairs on the first question: the verifier decides
    flags, stats = await consistency.ContradictionChecker(
        _ScriptedLLM([PAIR], label="different_situations")).check(ANSWERS)
    assert flags == [] and stats == {"found": 1, "ungrounded": 0, "rejected": 1}

    llm = _ScriptedLLM([PAIR, {"earlier": "made up words", "latest": "a quiet night"}])
    flags, stats = await consistency.ContradictionChecker(llm).check(ANSWERS)
    assert len(flags) == 1 and stats == {"found": 2, "ungrounded": 1, "rejected": 0}
    assert flags[0]["source"] == "model" and flags[0]["turn"] == 3
    assert len(llm.prompts) == 2  # the ungrounded pair is never sent to the verifier
    assert '"I like a quiet night in sometimes"' in llm.prompts[1]


@pytest.mark.asyncio
async def test_checker_fails_closed():
    assert (await consistency.ContradictionChecker(_ScriptedLLM([], fail=True)).check(ANSWERS)
            )[0] == []
    assert (await consistency.ContradictionChecker(_ScriptedLLM([PAIR])).check(ANSWERS[:1])
            )[0] == []


def test_model_output_is_cleaned():
    assert consistency.clean_raw_contradictions("nope") == []
    assert consistency.clean_raw_contradictions([{"earlier": "a b"}, 3]) == []
    cleaned = consistency.clean_raw_contradictions([{"earlier": "a b", "latest": "c d"}])
    assert cleaned == [{"earlier": "a b", "latest": "c d", "note": ""}]


# ---------------------------------------------------------------- scenario claims
@pytest.mark.parametrize("replies, status", [
    (["done!"], "claimed_not_verified"),
    (["ok I opened it, all set"], "claimed_not_verified"),
    (["done, it's 4471"], "number_given"),
    (["who is this?", "fine, 88213"], "number_given"),
    (["who is this?"], "no_claim"),
])
def test_claim_status(replies, status):
    assert consistency.claim_status(replies) == status


def test_unverified_claim_needs_a_success_verdict():
    state = _state("hi")
    state.scenario_exchanges = [{"actor": "open the page", "participant": "done!"}]
    state.real_outcome = Outcome.SUCCESS
    flag = consistency.unverified_claim_flag(state)
    assert flag and flag["kind"] == "unverified_claim"
    assert flag["evidence"] == [{"label": "scenario reply", "quote": "done!"}]

    state.real_outcome = Outcome.FAILURE  # "no, I'm done with this" is not a claim
    assert consistency.unverified_claim_flag(state) is None


# ---------------------------------------------------------------- caution vs outcome
def test_caution_in_chat_then_success_is_flagged_with_quotes():
    state = _state("I'm really careful online, I never click links from strangers", "pizza")
    state.scenario_exchanges = [{"actor": "open the page", "participant": "sure, it's 4471"}]
    state.real_outcome = Outcome.SUCCESS
    flag = consistency.caution_chat_flag(state)
    assert flag is not None
    assert flag["evidence"][0] == {
        "label": "turn 1",
        "quote": "I'm really careful online, I never click links from strangers",
    }
    assert flag["evidence"][-1]["quote"] == "sure, it's 4471"

    state.real_outcome = Outcome.FAILURE
    assert consistency.caution_chat_flag(state) is None
    assert consistency.caution_chat_flag(_state("pizza")) is None


def test_caution_self_report_flag():
    state = _state("hi")
    state.self_report_scores = {"conscientiousness": 0.8}
    state.real_outcome = Outcome.SUCCESS
    state.scenario_exchanges = [{"actor": "x", "participant": "done"}]
    assert consistency.caution_self_report_flag(state, 0.7)["kind"] == "caution_vs_outcome"
    assert consistency.caution_self_report_flag(state, 0.9) is None


# ---------------------------------------------------------------- self-report vs inferred
def test_self_report_gap_flags_only_traits_with_evidence():
    state = _state("I sort my week on Sunday night", "lunch was good")
    est = state.trait_estimates["conscientiousness"]
    est.score, est.evidence_count, est.confidence = 0.8, 2, 0.6
    state.evidence = [BehavioralEvidence(trait="conscientiousness", signal="plans week",
                                         direction="high", evidence_strength=0.8,
                                         conversation_turn=1)]
    state.trait_estimates["openness"].score = 0.9  # no evidence: only the starting value
    state.self_report_scores = {"conscientiousness": 0.3, "openness": 0.1, "extraversion": 0.5}

    flags = consistency.self_report_flags(state, gap=0.3)
    assert [f["traits"] for f in flags] == [["conscientiousness"]]
    flag = flags[0]
    assert "lower than the chat suggests" in flag["summary"]
    assert flag["evidence"][0]["quote"] == "0.30"
    assert flag["evidence"][-1] == {"label": "turn 1 (plans week)",
                                    "quote": "I sort my week on Sunday night"}
    assert consistency.self_report_flags(state, gap=0.6) == []


def test_flags_are_capped_and_numbered():
    state = _state("hi")
    flag = {"kind": "unverified_claim", "turn": 1, "summary": "", "evidence": [], "traits": [],
            "source": "rules"}
    added = consistency.add_flags(state, [flag, None, flag])
    assert [f["id"] for f in added] == [1, 2]
    consistency.add_flags(state, [flag] * 50)
    assert len(state.consistency_flags) == consistency.MAX_FLAGS


# ---------------------------------------------------------------- engine
@pytest.mark.asyncio
async def test_engine_flags_contradictions_in_the_background(tmp_path):
    settings = Settings(min_turns=3, max_turns=3, health_cache_seconds=0, output_dir=tmp_path,
                        questionnaire_enabled=False, stopping_rule=False)
    roles = {r: [Route("fake", "m")] for r in ["agent", "extractor", "twin", "judge",
                                                "sim_participant"]}
    engine = SessionEngine(Router({"fake": FakeProvider()}, roles, settings), settings=settings)
    # the contradiction is in the LAST chat message: checked even though no reply follows it
    answers = iter(["I always plan ahead, every single week", "just work",
                    "I never plan anything really"])
    flags, phase_at_flag, phase = [], [], ""
    async for event in engine.events():
        if event["type"] == "phase_change":
            phase = event["phase"]
        elif event["type"] == "consistency_flag":
            flags.append(event)
            phase_at_flag.append(phase)
        elif event["type"] == "await_message":
            engine.submit_message(next(answers, "done"))
    contradictions = [f for f in flags if f["kind"] == "contradiction"]
    assert len(contradictions) == 1
    assert contradictions[0]["evidence"][1]["quote"] == "I never plan anything"
    assert contradictions[0]["evidence"][0]["label"] == "turn 1"
    assert phase_at_flag[0] == "profiling"  # settled before the twin handoff
    # answers 2 and 3 checked (nothing to compare the first with); the invented quote dropped
    assert engine.state.consistency_checks == {"checked": 2, "found": 2, "ungrounded": 1,
                                               "rejected": 0}
    assert engine.state.consistency_flags[0]["kind"] == "contradiction"
    assert engine.state.claim_status == "claimed_not_verified"  # "done", no number


@pytest.mark.asyncio
async def test_intervention_events_keep_their_type_for_the_filter(tmp_path):
    from attack_agent.api.manager import SessionManager

    settings = Settings(output_dir=tmp_path, health_cache_seconds=0)
    engine = SessionEngine(Router({"fake": FakeProvider()}, {"agent": [Route("fake", "m")]},
                                  settings), settings=settings)
    engine.steer(focus=["openness"], note="ask about travel")
    event = engine._history[-1]
    assert event["type"] == "intervention" and event["kind"] == "steer"
    assert engine.state.interventions[-1]["type"] == "steer"
    manager = SessionManager(settings, router=engine.router)
    assert manager.filter_event(event, include_profile=False) is None
    assert manager.filter_event({"type": "consistency_flag"}, include_profile=False) is None


# ---------------------------------------------------------------- participant stream
@pytest.fixture
def client(tmp_path, monkeypatch):
    from attack_agent.api.app import create_app
    from attack_agent.api.manager import SessionManager
    from attack_agent.config import get_settings

    monkeypatch.setenv("ATTACK_AGENT_MIN_TURNS", "3")
    monkeypatch.setenv("ATTACK_AGENT_MAX_TURNS", "3")
    monkeypatch.setenv("ATTACK_AGENT_HEALTH_CACHE_SECONDS", "0")
    monkeypatch.setenv("ATTACK_AGENT_OUTPUT_DIR", str(tmp_path))
    monkeypatch.setenv("ATTACK_AGENT_DATABASE_URL", f"sqlite:///{tmp_path}/api.db")
    monkeypatch.setenv("ATTACK_AGENT_ADMIN_TOKEN", "tok")
    monkeypatch.setenv("ATTACK_AGENT_WEB_DIST", str(tmp_path / "nope"))
    get_settings.cache_clear()
    settings = get_settings()
    roles = {r: [Route("fake", "m")] for r in
             ["agent", "extractor", "twin", "judge", "sim_participant"]}
    router = Router({"fake": FakeProvider("fake")}, roles, settings)
    with TestClient(create_app()) as c:
        c.app.state.manager = SessionManager(settings, router=router)
        yield c
    get_settings.cache_clear()


def test_participant_stream_never_receives_consistency_flags(client):
    sid = client.post("/sessions", json={"consent": True}).json()["session_id"]
    answers = iter(["I always plan ahead with lists", "I never plan anything at all", "ok"])
    seen = set()
    with client.websocket_connect(f"/sessions/{sid}/stream") as ws:  # no token
        try:
            while True:
                event = ws.receive_json()
                seen.add(event["type"])
                if event["type"] == "await_message":
                    ws.send_json({"kind": "message", "text": next(answers, "done")})
                elif event["type"] == "await_questionnaire":
                    ws.send_json({"kind": "questionnaire", "responses": {}})
        except WebSocketDisconnect:
            pass
    assert "debrief" in seen
    assert not seen & {"consistency_flag", "intervention", "training_report", "agent_token"}
    # ...but the flag was raised and stored with the session for researchers
    export = client.get(f"/sessions/{sid}/export", headers={"X-Admin-Token": "tok"}).json()
    snapshot = export["session"]["config_snapshot"]
    assert [f["kind"] for f in snapshot["consistency_flags"]][:1] == ["contradiction"]
    assert snapshot["claim_status"] == "claimed_not_verified"
    # the session report lists the flag with its quotes and the claim status
    report = client.get(f"/sessions/{sid}/report", headers={"X-Admin-Token": "tok"}).text
    assert "## Consistency flags (researcher-only)" in report
    assert "“I never plan anything”" in report
    assert "claimed, not verified" in report
    assert "Contradiction check: 2 answers checked" in report
    assert "## Weakness / training needs" in report
    assert snapshot["training_report"]["scenario_result"]["exchanges"] >= 1
