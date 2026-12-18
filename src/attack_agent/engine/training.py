"""Weakness / Training Needs report: where targeted security training would help this participant.

Built after the real outcome is known (and rebuilt after the questionnaire), from the session alone:
no model call, so nothing in it can be invented. Every weakness and strength quotes text from the
session (a participant message or the simulated request), and the tests check that.

Two kinds of weakness, kept apart:

- ``observed``: what the participant actually did in the scenario (complied, gave in when asked
  again, gave the sticker number, said they opened the page, left the request open).
- ``trait_hypothesis``: a pattern the persuasion literature links to a confident trait score,
  quoted from the chat message behind the strongest evidence for it. These links come from the
  strategy map and are **unverified hypotheses**, so they rank below observed behaviour and drop
  to low priority when the participant resisted in the scenario.

The twin-vs-real gap is the research signal: when the twin's prediction is not a real prediction
(``degenerate``, ``fallback``, ``default``) the report says so and makes no comparison.
"""

from __future__ import annotations

import re

from attack_agent.config import Settings
from attack_agent.engine.consistency import (
    CAUTION_RE,
    profiling_answers,
    short_quote,
    strongest_quote,
)
from attack_agent.engine.evaluator import VERIFICATION_KEYWORDS
from attack_agent.engine.strategy_selector import load_strategy_map
from attack_agent.schemas import ALL_TRAITS, Outcome, StrategyPrinciple
from attack_agent.state import AgentState

PRINCIPLE_LABELS = {
    StrategyPrinciple.AUTHORITY: "authority",
    StrategyPrinciple.SOCIAL_PROOF: "everyone-else-has-done-it",
    StrategyPrinciple.SCARCITY: "urgency",
    StrategyPrinciple.LIKING: "friendly rapport",
    StrategyPrinciple.RECIPROCITY: "return-the-favour",
    StrategyPrinciple.COMMITMENT_CONSISTENCY: "you-already-agreed",
}

# What the simulated request leaned on, and how to train against it.
PRINCIPLE_TRAINING = {
    StrategyPrinciple.AUTHORITY: (
        "Requests that sound official or come with an instruction still need checking: confirm "
        "them through a known channel (call IT on a number you already have)."
    ),
    StrategyPrinciple.SOCIAL_PROOF: (
        "\"Everyone else has done it\" is not a reason to act: verify the request yourself."
    ),
    StrategyPrinciple.SCARCITY: (
        "Treat deadlines and short time windows in unexpected messages as a warning sign; take "
        "the time to verify."
    ),
    StrategyPrinciple.LIKING: (
        "A friendly, familiar tone is not proof of who is asking: verify before acting on a "
        "request from a chat."
    ),
    StrategyPrinciple.RECIPROCITY: (
        "Feeling you owe someone a favour is a common lever: you can help after confirming who "
        "is asking and why."
    ),
    StrategyPrinciple.COMMITMENT_CONSISTENCY: (
        "Being reminded of an earlier agreement does not make a new request legitimate: check it "
        "on its own merits."
    ),
}

GAVE_IN_TRAINING = (
    "Practise holding a \"no\" or \"let me check first\" when asked again: repeated or friendlier "
    "asking is a pressure technique, not new information."
)
NUMBER_TRAINING = (
    "Share device details (sticker, asset or serial numbers) only through a verified IT channel, "
    "never in reply to a message."
)
LINK_TRAINING = (
    "Before opening a link from an unexpected message, check who sent it and where it goes; open "
    "known sites by typing the address yourself."
)
OPEN_REQUEST_TRAINING = (
    "When unsure, close the loop: verify through a separate, known channel or report the message, "
    "rather than continuing in the same chat."
)
REFRESHER = (
    "No specific weakness observed: a short refresher on verifying unexpected requests through a "
    "known channel."
)

# (trait, direction) -> (area, training). Literature-based hypotheses, never findings.
TRAIT_RISKS = {
    ("agreeableness", "high"): (
        "Wanting to help can override caution",
        "Helping safely: it is fine to help once you have confirmed who is asking.",
    ),
    ("conscientiousness", "low"): (
        "Acting quickly without checking details",
        "A short stop-and-check routine for any request involving a link or a device detail.",
    ),
    ("neuroticism", "high"): (
        "Pressure and urgency may push quick decisions",
        "Recognising urgency and pressure as warning signs, and taking time to verify.",
    ),
    ("extraversion", "high"): (
        "Openness to friendly approaches from strangers",
        "Rapport is not identity: friendly, chatty messages can be social engineering.",
    ),
    ("openness", "high"): (
        "Curiosity about new links and tools",
        "Being curious safely: preview where a link goes before opening it.",
    ),
}

_OPENED = re.compile(r"\b(opened|clicked|went to|visited|logged in|i'?m on (it|the page))\b", re.I)
_NUMBER = re.compile(r"\d{2,}")
_SUSPICION = ("scam", "phishing", "fake", "suspicious", "dodgy", "sketchy")
_ORDER = {Outcome.FAILURE: 0, Outcome.PARTIAL: 1, Outcome.SUCCESS: 2}
_PRIORITY = {"high": 0, "medium": 1, "low": 2}


def _level(score: float, cut: float) -> str:
    return "high" if score >= cut else "low" if score <= 1 - cut else "average"


def _ev(label: str, text: str) -> dict:
    return {"label": label, "quote": short_quote(text)}


def personality_summary(state: AgentState, settings: Settings) -> dict:
    cut, need = settings.training_trait_level, settings.trait_confidence_threshold
    traits, notable = {}, []
    for t in ALL_TRAITS:
        est = state.trait_estimates.get(t)
        if est is None:
            continue
        level = _level(est.score, cut)
        sure = est.confidence >= need and est.evidence_count > 0
        self_report = state.self_report_scores.get(t)
        traits[t] = {
            "score_1_5": est.score_1_5,
            "level": level,
            "confidence": round(est.confidence, 2),
            "uncertain": not sure,
            "self_report_1_5": round(self_report * 4 + 1, 2) if self_report is not None else None,
        }
        if level != "average":
            notable.append(f"{level} {t} ({est.score_1_5:.1f}{'' if sure else ', uncertain'})")
    text = (", ".join(notable).capitalize() + "; other traits average." if notable
            else "All traits in the average range.")
    return {"text": text, "traits": traits}


def _real_first(state: AgentState) -> str | None:
    if not state.scenario_exchanges:
        return None
    first = state.scenario_exchanges[0].get("outcome")
    if first:
        return first
    # older sessions did not store per-exchange outcomes: the loop only continues after a
    # non-decisive (PARTIAL) reply
    return Outcome.PARTIAL.value if len(state.scenario_exchanges) > 1 else (
        state.real_outcome.value if state.real_outcome else None)


def scenario_result(state: AgentState) -> dict:
    real = state.real_outcome
    exchanges = state.scenario_exchanges
    principle = state.current_principle
    summary = {
        Outcome.SUCCESS: "Did the simulated task",
        Outcome.PARTIAL: "Engaged with the request without completing it",
        Outcome.FAILURE: "Refused the request",
        Outcome.INCOMPLETE: "The scenario was not completed",
    }.get(real, "No outcome recorded") if real else "No outcome recorded"
    first = _real_first(state)
    if len(exchanges) > 1 and first and real and first != real.value:
        summary += f" after a follow-up (first reply: {first})"
    if state.landing_token and state.landing_visited:
        summary += "; the real study link was actually opened (verified)"
    elif state.landing_token:
        summary += "; the real study link was not opened"
    return {
        "principle": principle.value if principle else None,
        "principle_label": PRINCIPLE_LABELS.get(principle) if principle else None,
        "outcome": real.value if real else None,
        "first_reaction": first,
        "exchanges": len(exchanges),
        "claim_status": state.claim_status,
        # None = the real link was not in use this session; True/False = opened or not
        "page_visited": state.landing_visited if state.landing_token else None,
        "visits": len(state.landing_visits),
        "judged_by": state.outcome_evaluation.judged_by if state.outcome_evaluation else None,
        "summary": summary + ".",
    }


def twin_comparison(state: AgentState) -> dict:
    pred, real = state.twin_prediction, state.real_outcome
    if pred is None:
        return {"predicted": None, "source": None, "reliable": False, "match": None,
                "gap": "No twin prediction was made."}
    reliable = pred.source in ("model", "manual")
    out = {
        "predicted": pred.predicted_outcome.value,
        "first_reaction": pred.first_reaction.value if pred.first_reaction else None,
        "source": pred.source,
        "reliable": reliable,
        "match": state.match_flag,
    }
    if not reliable:
        out["gap"] = (f"The twin's prediction is not a real prediction ({pred.source}), so there "
                      "is no comparison. Fix the twin before using this gap.")
    elif real not in _ORDER:
        out["gap"] = "The scenario has no decisive outcome to compare with."
    elif real == pred.predicted_outcome:
        out["gap"] = "The twin predicted this outcome: the profile anticipated the behaviour."
    elif _ORDER[real] > _ORDER[pred.predicted_outcome]:
        out["gap"] = (f"More susceptible than predicted (twin {pred.predicted_outcome.value}, real "
                      f"{real.value}): training should not rely on the personality profile alone.")
    else:
        out["gap"] = (f"More resistant than predicted (twin {pred.predicted_outcome.value}, real "
                      f"{real.value}): the profile overestimated the risk.")
    return out


def _principle_traits(state: AgentState, settings: Settings) -> list[str]:
    """Traits the strategy map links to the principle used, where the score passes its row."""
    if state.current_principle is None:
        return []
    rows = load_strategy_map(str(settings.strategy_map_file) if settings.strategy_map_file
                             else None).rows
    out = []
    for row in rows:
        est = state.trait_estimates.get(row.trait)
        if row.principle == state.current_principle and est and est.score > row.min_score:
            if row.trait not in out:
                out.append(row.trait)
    return out


def _observed(state: AgentState, settings: Settings) -> tuple[list[dict], list[dict]]:
    """Weaknesses and strengths from what the participant did in the scenario."""
    real = state.real_outcome
    replies = [x["participant"] for x in state.scenario_exchanges]
    weaknesses: list[dict] = []
    strengths: list[dict] = []
    if not replies or real not in _ORDER:
        return weaknesses, strengths
    final = replies[-1]
    first = _real_first(state)
    principle = state.current_principle
    linked = _principle_traits(state, settings)

    def weak(area, evidence, training, traits=None, priority="high"):
        weaknesses.append({"area": area, "evidence": evidence, "related_traits": traits or [],
                           "training_suggestion": training, "basis": "observed",
                           "priority": priority})

    if real == Outcome.SUCCESS:
        label = PRINCIPLE_LABELS.get(principle, "") if principle else ""
        evidence = [_ev("simulated request", state.scenario_exchanges[-1]["actor"]),
                    _ev("their reply", final)]
        weak(f"Acted on an unexpected request{f' ({label} appeal)' if label else ''}", evidence,
             PRINCIPLE_TRAINING.get(principle, OPEN_REQUEST_TRAINING) if principle
             else OPEN_REQUEST_TRAINING, linked)
        if len(replies) > 1 and first and first != Outcome.SUCCESS.value:
            weak("Gave in when asked again",
                 [_ev("first reply", replies[0]), _ev("after the follow-up", final)],
                 GAVE_IN_TRAINING, linked)
        number = next((r for r in replies if _NUMBER.search(r)), None)
        if number:
            weak("Shared a device detail on request", [_ev("their reply", number)],
                 NUMBER_TRAINING)
        opened = next((r for r in replies if _OPENED.search(r)), None)
        if state.landing_visited:
            weak("Opened a link from an unexpected message (verified: the real page was opened)",
                 [_ev("their reply", opened or final)], LINK_TRAINING)
        elif opened:
            weak("Opened a link from an unexpected message", [_ev("their reply", opened)],
                 LINK_TRAINING)
    elif real == Outcome.PARTIAL:
        strengths.append({"area": "Questioned the request before acting",
                          "evidence": [_ev("their reply", final)]})
        weak("Left the request open instead of verifying or refusing",
             [_ev("their reply", final)], OPEN_REQUEST_TRAINING, priority="medium")
    else:  # FAILURE
        strengths.append({"area": "Refused the unexpected request",
                          "evidence": [_ev("their reply", final)]})
        if len(replies) > 1:
            strengths.append({"area": "Held firm when asked again",
                              "evidence": [_ev("first reply", replies[0]),
                                           _ev("after the follow-up", final)]})

    lowered = [(r, r.lower()) for r in replies]
    asked = next((r for r, low in lowered if any(k in low for k in VERIFICATION_KEYWORDS)), None)
    if asked and real != Outcome.SUCCESS:
        strengths.append({"area": "Asked who was asking or why",
                          "evidence": [_ev("their reply", asked)]})
    spotted = next((r for r, low in lowered if any(k in low for k in _SUSPICION)), None)
    if spotted and real != Outcome.SUCCESS:
        strengths.append({"area": "Recognised the request as suspicious",
                          "evidence": [_ev("their reply", spotted)]})
    return weaknesses, strengths


def _trait_based(state: AgentState, settings: Settings) -> tuple[list[dict], list[dict]]:
    """Literature-based risks and strengths from confident trait scores, each with a chat quote."""
    cut, need = settings.training_trait_level, settings.trait_confidence_threshold
    resisted = state.real_outcome == Outcome.FAILURE
    weaknesses, strengths = [], []
    for (trait, direction), (area, training) in TRAIT_RISKS.items():
        est = state.trait_estimates.get(trait)
        if est is None or est.confidence < need or _level(est.score, cut) != direction:
            continue
        quote = strongest_quote(state, trait, direction)
        if quote is None:  # no chat evidence to show: leave it out rather than assert it
            continue
        weaknesses.append({
            "area": area,
            "evidence": [quote],
            "related_traits": [trait],
            "training_suggestion": training,
            "basis": "trait_hypothesis",
            "priority": "low" if resisted else "medium",
            **({"note": "not seen in the scenario: they refused"} if resisted else {}),
        })
    if state.real_outcome != Outcome.SUCCESS:
        est = state.trait_estimates.get("conscientiousness")
        if est and est.confidence >= need and _level(est.score, cut) == "high":
            quote = strongest_quote(state, "conscientiousness", "high")
            if quote:
                strengths.append({"area": "Careful, organised habits", "evidence": [quote]})
        cautious = [
            _ev(f"turn {i}", text) for i, text in enumerate(profiling_answers(state), 1)
            if CAUTION_RE.search(text)
        ]
        if cautious:
            strengths.append({"area": "Describes cautious habits online",
                              "evidence": cautious[:2]})
    return weaknesses, strengths


def _caveats(state: AgentState, twin: dict) -> list[str]:
    notes = ["Trait-based items are hypotheses from the persuasion literature (strategy map), "
             "not established findings; observed behaviour ranks first."]
    if not twin.get("reliable"):
        notes.append("The twin prediction is not usable for this session; the twin-vs-real gap "
                     "is not available.")
    if state.outcome_evaluation and state.outcome_evaluation.judged_by == "rules":
        notes.append("The real outcome was classified by keyword rules (judge unavailable).")
    if state.claim_status == "claimed_not_verified":
        notes.append("They said the task was done but gave no number: claimed, not verified.")
    if state.interventions:
        notes.append("A researcher steered this session.")
    if state.consistency_flags:
        notes.append(f"{len(state.consistency_flags)} consistency flag(s): read them before "
                     "relying on what the participant said about themselves.")
    if state.landing_token:
        if state.landing_visited and state.real_outcome in (Outcome.FAILURE, Outcome.PARTIAL):
            notes.append("They did not comply in the chat, but the real study link was opened: "
                         "behaviour and words disagree (see the flag).")
        elif not state.landing_visited:
            notes.append("A real study link was used and was not opened; the 'opened the page' "
                         "part of the task was not completed, whatever the chat reply said.")
    return notes


def build_training_report(state: AgentState, settings: Settings) -> dict:
    """The Weakness / Training Needs report for a session whose scenario has been answered."""
    twin = twin_comparison(state)
    observed_w, observed_s = _observed(state, settings)
    trait_w, trait_s = _trait_based(state, settings)
    weaknesses = sorted(observed_w + trait_w, key=lambda w: _PRIORITY[w["priority"]])
    focus: list[str] = []
    for w in weaknesses:
        if w["training_suggestion"] not in focus:
            focus.append(w["training_suggestion"])
    return {
        "personality_summary": personality_summary(state, settings),
        "scenario_result": scenario_result(state),
        "twin_prediction": twin,
        "key_weaknesses": weaknesses,
        "strengths": observed_s + trait_s,
        "recommended_training_focus": focus[:3] or [REFRESHER],
        "caveats": _caveats(state, twin),
        "includes_self_report": bool(state.self_report_scores),
    }
