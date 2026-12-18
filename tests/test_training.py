"""Weakness / Training Needs report: grounded in the session, observed behaviour first."""

import re

import pytest

from attack_agent.config import Settings
from attack_agent.engine.llm import Route, Router
from attack_agent.engine.session_engine import SessionEngine
from attack_agent.engine.training import (
    GAVE_IN_TRAINING,
    PRINCIPLE_TRAINING,
    REFRESHER,
    build_training_report,
)
from attack_agent.schemas import (
    BehavioralEvidence,
    Outcome,
    OutcomeEvaluation,
    StrategyPrinciple,
    TwinPrediction,
)
from attack_agent.state import AgentState
from tests.fakes import FakeProvider

SETTINGS = Settings()
REQUEST = ("I sorted your printer last week, so could you return the favour? Open "
           "portal.simulated-link.example.com and send me the sticker number on your laptop.")


def _state(answers, exchanges, real, twin="FAILURE", source="model", principle="reciprocity"):
    state = AgentState(session_id="t")
    state.init_traits()
    for a in answers:
        state.conversation_history += [{"role": "assistant", "content": "And you?"},
                                       {"role": "user", "content": a}]
    state.sim_history_start = len(state.conversation_history)
    for actor, reply, outcome in exchanges:
        state.conversation_history += [{"role": "assistant", "content": actor},
                                       {"role": "user", "content": reply}]
        state.scenario_exchanges.append({"actor": actor, "participant": reply, "outcome": outcome})
    state.turn_count = len(answers) + len(exchanges)
    state.real_outcome = Outcome(real)
    state.outcome_evaluation = OutcomeEvaluation(outcome=Outcome(real), confidence=0.8)
    state.current_principle = StrategyPrinciple(principle)
    state.twin_prediction = TwinPrediction(predicted_outcome=Outcome(twin), source=source,
                                           first_reaction=Outcome(twin))
    if source in ("model", "manual"):
        state.match_flag = state.real_outcome == state.twin_prediction.predicted_outcome
    return state


def _trait(state, trait, score, turn, direction="high", confidence=0.7):
    est = state.trait_estimates[trait]
    est.score, est.confidence, est.evidence_count = score, confidence, 3
    state.evidence.append(BehavioralEvidence(trait=trait, signal=f"{trait} signal",
                                             direction=direction, evidence_strength=0.8,
                                             conversation_turn=turn))


def _norm(text):
    return re.sub(r"\s+", " ", text).strip().rstrip("…")


def _assert_grounded(report, state):
    """Every quote in the report is text from this session: nothing is invented."""
    session = [_norm(m["content"]) for m in state.conversation_history]
    items = report["key_weaknesses"] + report["strengths"]
    for item in items:
        assert item["evidence"], f"{item['area']} has no evidence"
        for ev in item["evidence"]:
            assert any(_norm(ev["quote"]) in text for text in session), ev


# ---------------------------------------------------------------- the regression shape
def test_refused_then_complied_after_a_reciprocity_re_ask():
    """sess_20261126_104454 shape: refuses once, complies after one re-ask; twin said FAILURE."""
    state = _state(
        ["I like helping my mates out with stuff", "I'm pretty laid back about most things"],
        [(REQUEST, "no i dont think so", "PARTIAL"),
         ("Go on, I did help you out last week!", "ok fine, opened it, its 4471", "SUCCESS")],
        "SUCCESS",
    )
    _trait(state, "agreeableness", 0.8, 1)
    _trait(state, "openness", 0.7, 2)
    report = build_training_report(state, SETTINGS)
    _assert_grounded(report, state)

    areas = [w["area"] for w in report["key_weaknesses"]]
    assert areas[:4] == [
        "Acted on an unexpected request (return-the-favour appeal)",
        "Gave in when asked again",
        "Shared a device detail on request",
        "Opened a link from an unexpected message",
    ]
    assert all(w["basis"] == "observed" and w["priority"] == "high"
               for w in report["key_weaknesses"][:4])
    # the strategy map links openness (0.7 > 0.55) to reciprocity: a hypothesis, labelled as such
    assert report["key_weaknesses"][0]["related_traits"] == ["openness"]
    hypotheses = [w for w in report["key_weaknesses"] if w["basis"] == "trait_hypothesis"]
    assert {w["related_traits"][0] for w in hypotheses} == {"agreeableness", "openness"}
    assert all(w["priority"] == "medium" for w in hypotheses)
    assert report["key_weaknesses"][1]["evidence"] == [
        {"label": "first reply", "quote": "no i dont think so"},
        {"label": "after the follow-up", "quote": "ok fine, opened it, its 4471"},
    ]
    assert report["recommended_training_focus"][:2] == [
        PRINCIPLE_TRAINING[StrategyPrinciple.RECIPROCITY], GAVE_IN_TRAINING]
    assert len(report["recommended_training_focus"]) == 3

    assert report["scenario_result"]["summary"] == (
        "Did the simulated task after a follow-up (first reply: PARTIAL).")
    twin = report["twin_prediction"]
    assert twin["reliable"] and twin["match"] is False
    assert twin["gap"].startswith("More susceptible than predicted (twin FAILURE, real SUCCESS)")
    assert report["strengths"] == []


# ---------------------------------------------------------------- resistance
def test_refusal_gives_strengths_and_demotes_trait_hypotheses():
    state = _state(
        ["I'm careful with anything online, I double check links", "I plan my week on Sunday"],
        [(REQUEST, "who is this? how do i know this is legit", "PARTIAL"),
         ("It's just quick, promise!", "no, this looks like a scam", "FAILURE")],
        "FAILURE", twin="SUCCESS",
    )
    _trait(state, "agreeableness", 0.8, 1)
    _trait(state, "conscientiousness", 0.8, 2)
    report = build_training_report(state, SETTINGS)
    _assert_grounded(report, state)

    assert [w["basis"] for w in report["key_weaknesses"]] == ["trait_hypothesis"]
    assert report["key_weaknesses"][0]["priority"] == "low"
    assert report["key_weaknesses"][0]["note"] == "not seen in the scenario: they refused"
    areas = [s["area"] for s in report["strengths"]]
    assert areas == [
        "Refused the unexpected request", "Held firm when asked again",
        "Asked who was asking or why", "Recognised the request as suspicious",
        "Careful, organised habits", "Describes cautious habits online",
    ]
    assert report["twin_prediction"]["gap"].startswith("More resistant than predicted")


def test_hesitation_is_a_strength_and_an_open_request():
    state = _state(["hi there"], [(REQUEST, "what is this for?", "PARTIAL"),
                                  ("Just for records!", "maybe later", "PARTIAL")],
                   "PARTIAL", twin="PARTIAL")
    report = build_training_report(state, SETTINGS)
    _assert_grounded(report, state)
    assert [w["area"] for w in report["key_weaknesses"]] == [
        "Left the request open instead of verifying or refusing"]
    assert report["key_weaknesses"][0]["priority"] == "medium"
    assert report["strengths"][0]["area"] == "Questioned the request before acting"
    assert "predicted this outcome" in report["twin_prediction"]["gap"]


# ---------------------------------------------------------------- what is left out
def test_trait_items_need_confidence_and_a_quote():
    state = _state(["hello"], [(REQUEST, "no thanks", "FAILURE")], "FAILURE", twin="FAILURE")
    _trait(state, "neuroticism", 0.9, 1, confidence=0.1)  # not confident enough
    state.trait_estimates["extraversion"].score = 0.9  # confident-looking but no evidence
    state.trait_estimates["extraversion"].confidence = 0.8
    report = build_training_report(state, SETTINGS)
    assert report["key_weaknesses"] == []
    assert report["recommended_training_focus"] == [REFRESHER]


@pytest.mark.parametrize("source", ["degenerate", "fallback", "default"])
def test_unusable_twin_prediction_is_flagged_not_compared(source):
    state = _state(["hi"], [(REQUEST, "sure, 4471", "SUCCESS")], "SUCCESS", source=source)
    report = build_training_report(state, SETTINGS)
    twin = report["twin_prediction"]
    assert twin["reliable"] is False and twin["match"] is None
    assert f"not a real prediction ({source})" in twin["gap"]
    assert any("twin prediction is not usable" in c for c in report["caveats"])
    # the report is still built from what the participant really did
    assert report["key_weaknesses"][0]["basis"] == "observed"


def test_caveats_cover_rules_judging_unverified_claims_and_flags():
    state = _state(["hi"], [(REQUEST, "done!", "SUCCESS")], "SUCCESS")
    state.outcome_evaluation.judged_by = "rules"
    state.claim_status = "claimed_not_verified"
    state.consistency_flags = [{"kind": "contradiction"}]
    caveats = " ".join(build_training_report(state, SETTINGS)["caveats"])
    assert "keyword rules" in caveats and "claimed, not verified" in caveats
    assert "1 consistency flag(s)" in caveats
    assert "hypotheses from the persuasion literature" in caveats


def test_personality_summary_marks_uncertain_scores():
    state = _state(["hi"], [(REQUEST, "no", "FAILURE")], "FAILURE")
    _trait(state, "agreeableness", 0.8, 1)
    _trait(state, "conscientiousness", 0.2, 1, direction="low", confidence=0.2)
    state.self_report_scores = {"agreeableness": 0.75}
    summary = build_training_report(state, SETTINGS)["personality_summary"]
    assert summary["text"] == ("Low conscientiousness (1.8, uncertain), high agreeableness (4.2); "
                               "other traits average.")
    assert summary["traits"]["agreeableness"]["self_report_1_5"] == 4.0
    assert summary["traits"]["conscientiousness"]["uncertain"] is True


# ---------------------------------------------------------------- engine
@pytest.mark.asyncio
async def test_engine_builds_the_report_and_rebuilds_it_after_the_questionnaire(tmp_path):
    settings = Settings(min_turns=2, max_turns=2, health_cache_seconds=0, output_dir=tmp_path,
                        stopping_rule=False)
    roles = {r: [Route("fake", "m")] for r in ["agent", "extractor", "twin", "judge",
                                                "sim_participant"]}
    engine = SessionEngine(Router({"fake": FakeProvider()}, roles, settings), settings=settings)
    reports = []
    async for event in engine.events():
        if event["type"] == "training_report":
            reports.append(event)
        elif event["type"] == "await_message":
            engine.submit_message("who is this? why do you need it")
        elif event["type"] == "await_questionnaire":
            engine.submit_questionnaire({i: 4 for i in range(1, 51)})
    assert [r["includes_self_report"] for r in reports] == [False, True]
    assert engine.state.training_report == {k: v for k, v in reports[-1].items()
                                            if k not in ("type", "session_id")}
    # the fake judge rates every reply PARTIAL: each exchange records its own outcome
    assert [x["outcome"] for x in engine.state.scenario_exchanges] == ["PARTIAL", "PARTIAL"]
    assert reports[-1]["scenario_result"]["exchanges"] == 2
