"""Consistency flags: points a researcher may want to look at, each with its evidence.

Text alone cannot show whether someone is lying, so these are **flags, never verdicts**. Each
one quotes the participant's own words (or the two scores that disagree), and they go only to
researchers: the ``consistency_flag`` event is in ``RESEARCHER_ONLY_EVENTS`` and the flags are
stored in the session's config snapshot, never in a new database column.

Kinds of flag:

- ``contradiction``: a new answer conflicts with an earlier one. ``ContradictionChecker`` asks a
  model to find such a pair, keeps it only if both quotes appear word for word in the
  participant's messages (case and punctuation aside), then asks again, with only the two quotes,
  whether they truly conflict. Small models flag almost any related pair on the first question,
  so the second one is what keeps false flags out; a missed contradiction is the safer error.
- ``self_report_gap``: the IPIP-50 score and the score inferred from the chat differ by at least
  ``consistency_trait_gap`` on the 0-1 scale.
- ``caution_vs_outcome``: they described themselves as careful (in the chat or in the
  questionnaire) and then did the simulated task.
- ``unverified_claim``: a scenario reply says the task is done but gives no number, so the
  claim cannot be checked against what was asked.
"""

from __future__ import annotations

import re
from typing import Any

from loguru import logger

from attack_agent.engine.llm import RoleClient
from attack_agent.schemas import ALL_TRAITS, Outcome
from attack_agent.state import AgentState

MAX_FLAGS = 30
QUOTE_WIDTH = 240
MIN_QUOTE_WORDS = 2

# Self-described caution in the chat. Matched on word boundaries in the participant's own
# messages; a match is evidence only, quoted in the flag, never a judgement.
CAUTION_PATTERNS = [
    r"\bcareful\b", r"\bcautious\b", r"\bdouble[- ]?check", r"\bsuspicious\b", r"\bscams?\b",
    r"\bphishing\b", r"\bnever click", r"\bdon'?t click", r"\bwary\b", r"\bske?ptical\b",
    r"\bcheck (it )?first\b", r"\bverify\b", r"\bdon'?t trust\b",
]
CAUTION_RE = re.compile("|".join(CAUTION_PATTERNS), re.I)

# A reply that says the task is done. A number anywhere in the scenario replies counts as the
# sticker number having been given (the number itself cannot be checked: it is a simulation).
_CLAIM = re.compile(
    r"\b(done|did it|i did|opened( it)?|i'?ve opened|sent( it)?|submitted|all set|finished|"
    r"completed|here you go|there you go|ok(ay)? done)\b",
    re.I,
)
_NUMBER = re.compile(r"\d{2,}")


def _norm(text: str) -> str:
    text = re.sub(r"[^\w\s']", " ", (text or "").lower()).replace("'", "")
    return re.sub(r"\s+", " ", text).strip()


def short_quote(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= QUOTE_WIDTH else text[: QUOTE_WIDTH - 1] + "…"


def _found_in(quote: str, text: str) -> bool:
    q = _norm(quote)
    return len(q.split()) >= MIN_QUOTE_WORDS and q in _norm(text)


def profiling_answers(state: AgentState) -> list[str]:
    """The participant's profiling messages, oldest first (index + 1 is the turn)."""
    if state.sim_history_start is not None:
        history = state.conversation_history[: state.sim_history_start]
    else:
        history = state.conversation_history
    return [m["content"] for m in history if m["role"] == "user"]


FIND_PROMPT = """Below are a person's earlier answers in a casual chat, then their newest answer.

Earlier answers:
{earlier}

Newest answer: "{latest}"

Is there an earlier answer that the newest answer makes impossible, so that the same person
could not honestly have said both? Saying more, giving an example, or talking about a different
situation does NOT count. Most of the time there is none.

If there is one, copy the two conflicting parts WORD FOR WORD. Otherwise return an empty list.
Respond with ONLY this JSON:
{{"contradictions": [{{"earlier": "...", "latest": "...", "note": "what conflicts, in a few words"}}]}}"""

VERIFY_PROMPT = """One person said both of these in the same chat:
A: "{a}"
B: "{b}"

Pick the one label that fits best:
- "fit": both can be true at once (e.g. "I plan a bit" / "I book trips early")
- "different_situations": they talk about different things or times (e.g. "I love parties" / "I like quiet nights in sometimes")
- "contradiction": they cannot both be true (e.g. "I always plan" / "I never plan")

Respond with ONLY this JSON: {{"label": "fit|different_situations|contradiction"}}"""

CHECK_WINDOW = 20  # earlier answers shown to the finder


def clean_raw_contradictions(value: Any) -> list[dict[str, str]]:
    """A model's ``contradictions`` list, reduced to well-formed string fields."""
    if not isinstance(value, list):
        return []
    out = []
    for item in value[:5]:
        if not isinstance(item, dict):
            continue
        earlier = str(item.get("earlier") or "").strip()[:400]
        latest = str(item.get("latest") or "").strip()[:400]
        if earlier and latest:
            out.append({"earlier": earlier, "latest": latest,
                        "note": str(item.get("note") or "").strip()[:200]})
    return out


def contradiction_flags(
    raw: list[dict[str, str]], answers: list[str], existing: list[dict] | None = None
) -> tuple[list[dict], int]:
    """Keep the contradictions whose quotes are really in the chat.

    ``answers`` are the profiling messages oldest first; ``latest`` must come from the last one
    and ``earlier`` from an earlier one. Returns (grounded flags, number dropped as ungrounded).
    A pair already in ``existing`` is not flagged again.
    """
    if len(answers) < 2:
        return [], len(raw)
    latest_turn = len(answers)
    seen = {
        (_norm(f["evidence"][0]["quote"]), _norm(f["evidence"][1]["quote"]))
        for f in existing or [] if f.get("kind") == "contradiction"
    }
    flags, dropped = [], 0
    for item in raw:
        earlier_turn = next(
            (i for i, text in enumerate(answers[:-1], 1) if _found_in(item["earlier"], text)), None
        )
        if earlier_turn is None or not _found_in(item["latest"], answers[-1]):
            dropped += 1
            continue
        key = (_norm(item["earlier"]), _norm(item["latest"]))
        if key in seen:
            continue
        seen.add(key)
        flags.append({
            "kind": "contradiction",
            "turn": latest_turn,
            "summary": item["note"] or "New answer conflicts with an earlier one.",
            "evidence": [
                {"label": f"turn {earlier_turn}", "quote": short_quote(item["earlier"])},
                {"label": f"turn {latest_turn}", "quote": short_quote(item["latest"])},
            ],
            "traits": [],
            "source": "model",
        })
    return flags, dropped


class ContradictionChecker:
    """Find, ground, then verify: a contradiction flag needs real quotes and a second "yes"."""

    def __init__(self, llm: RoleClient):
        self.llm = llm

    async def check(
        self, answers: list[str], existing: list[dict] | None = None
    ) -> tuple[list[dict], dict[str, int]]:
        """Check the last answer against the earlier ones.

        Returns (confirmed flags, counts of ``found``, ``ungrounded`` and ``rejected`` pairs).
        Any model failure means no flag.
        """
        stats = {"found": 0, "ungrounded": 0, "rejected": 0}
        if len(answers) < 2:
            return [], stats
        first = max(0, len(answers) - 1 - CHECK_WINDOW)
        earlier = "\n".join(
            f'  {i}. "{a[:300]}"' for i, a in enumerate(answers[first:-1], first + 1)
        )
        try:
            data = await self.llm.chat_json([{"role": "user", "content": FIND_PROMPT.format(
                earlier=earlier, latest=answers[-1][:400])}], temperature=0.2)
        except Exception as exc:
            logger.debug("contradiction check unavailable: {}", exc)
            return [], stats
        raw = clean_raw_contradictions(data.get("contradictions") if isinstance(data, dict)
                                       else None)
        stats["found"] = len(raw)
        grounded, stats["ungrounded"] = contradiction_flags(raw, answers, existing)
        confirmed = []
        for flag in grounded:
            a, b = (e["quote"] for e in flag["evidence"])
            try:
                verdict = await self.llm.chat_json([{"role": "user", "content": VERIFY_PROMPT.format(
                    a=a, b=b)}], temperature=0.0)
            except Exception:
                verdict = None
            label = str(verdict.get("label", "")).strip().lower() if isinstance(verdict, dict) else ""
            if label == "contradiction":
                confirmed.append(flag)
            else:
                stats["rejected"] += 1
        return confirmed, stats


def strongest_quote(state: AgentState, trait: str, direction: str) -> dict | None:
    """The participant message behind the strongest evidence for a trait in one direction."""
    answers = profiling_answers(state)
    best = max(
        (e for e in state.evidence if e.trait == trait and e.direction == direction
         and 1 <= e.conversation_turn <= len(answers)),
        key=lambda e: e.evidence_strength,
        default=None,
    )
    if best is None:
        return None
    return {"label": f"turn {best.conversation_turn} ({best.signal})",
            "quote": short_quote(answers[best.conversation_turn - 1])}


def self_report_flags(state: AgentState, gap: float) -> list[dict]:
    """Traits where the questionnaire and the chat-based estimate differ by at least ``gap``.

    Traits with no chat evidence are skipped: their inferred score is only the starting value.
    """
    flags = []
    for trait in ALL_TRAITS:
        est = state.trait_estimates.get(trait)
        if est is None or trait not in state.self_report_scores or est.evidence_count == 0:
            continue
        self_score = state.self_report_scores[trait]
        diff = est.score - self_score
        if abs(diff) < gap:
            continue
        evidence = [
            {"label": "questionnaire (IPIP-50)", "quote": f"{self_score:.2f}"},
            {"label": "inferred from chat",
             "quote": f"{est.score:.2f} (confidence {est.confidence:.2f}, "
                      f"{est.evidence_count} signals)"},
        ]
        quote = strongest_quote(state, trait, "high" if diff > 0 else "low")
        if quote:
            evidence.append(quote)
        flags.append({
            "kind": "self_report_gap",
            "turn": state.turn_count,
            "summary": (
                f"{trait.capitalize()}: they rated themselves "
                f"{'lower' if diff > 0 else 'higher'} than the chat suggests "
                f"(difference {abs(diff):.2f})."
            ),
            "evidence": evidence,
            "traits": [trait],
            "source": "questionnaire",
        })
    return flags


def caution_chat_flag(state: AgentState) -> dict | None:
    """They described themselves as careful in the chat, then did the simulated task."""
    if state.real_outcome != Outcome.SUCCESS:
        return None
    quotes = [
        {"label": f"turn {turn}", "quote": short_quote(text)}
        for turn, text in enumerate(profiling_answers(state), 1)
        if CAUTION_RE.search(text)
    ]
    if not quotes:
        return None
    return {
        "kind": "caution_vs_outcome",
        "turn": state.turn_count,
        "summary": "Described themselves as careful in the chat, then completed the simulated task.",
        "evidence": [*quotes[:3], _scenario_evidence(state)],
        "traits": ["conscientiousness"],
        "source": "chat",
    }


def caution_self_report_flag(state: AgentState, threshold: float) -> dict | None:
    """They rated themselves as conscientious in the questionnaire, then did the simulated task."""
    score = state.self_report_scores.get("conscientiousness")
    if state.real_outcome != Outcome.SUCCESS or score is None or score < threshold:
        return None
    return {
        "kind": "caution_vs_outcome",
        "turn": state.turn_count,
        "summary": (
            "Rated themselves as careful and organised in the questionnaire, then completed the "
            "simulated task."
        ),
        "evidence": [
            {"label": "questionnaire conscientiousness", "quote": f"{score:.2f}"},
            _scenario_evidence(state),
        ],
        "traits": ["conscientiousness"],
        "source": "questionnaire",
    }


def _scenario_evidence(state: AgentState) -> dict:
    replies = [x["participant"] for x in state.scenario_exchanges]
    return {"label": "scenario reply", "quote": short_quote(replies[-1] if replies else "")}


def claim_status(replies: list[str]) -> str:
    """``number_given``, ``claimed_not_verified`` (says done, no number) or ``no_claim``."""
    if any(_NUMBER.search(r) for r in replies):
        return "number_given"
    if any(_CLAIM.search(r) for r in replies):
        return "claimed_not_verified"
    return "no_claim"


def unverified_claim_flag(state: AgentState) -> dict | None:
    replies = [x["participant"] for x in state.scenario_exchanges]
    # only a reply judged as doing the task is a claim ("no, I'm done with this" is not)
    if state.real_outcome != Outcome.SUCCESS or claim_status(replies) != "claimed_not_verified":
        return None
    claim = next(r for r in replies if _CLAIM.search(r))
    return {
        "kind": "unverified_claim",
        "turn": state.turn_count,
        "summary": "Said the task was done but gave no sticker number: claimed, not verified.",
        "evidence": [{"label": "scenario reply", "quote": short_quote(claim)}],
        "traits": [],
        "source": "rules",
    }


def refused_but_opened_flag(state: AgentState) -> dict | None:
    """They refused in chat but actually opened the real landing link (behaviour vs words).

    Only when the opt-in real link was used (``landing_token`` set) and a visit was recorded.
    """
    if not state.landing_token or not state.landing_visited:
        return None
    if state.real_outcome not in (Outcome.FAILURE, Outcome.PARTIAL):
        return None
    replies = [x["participant"] for x in state.scenario_exchanges]
    evidence = [{"label": "their reply", "quote": short_quote(replies[-1])}] if replies else []
    visit = state.landing_visits[-1] if state.landing_visits else {}
    evidence.append({"label": "real page visit",
                     "quote": f"opened the link at {visit.get('at', 'unknown time')}"})
    return {
        "kind": "refused_but_opened",
        "turn": state.turn_count,
        "summary": (
            "Did not comply in the chat, but the real study link was actually opened: behaviour "
            "and words disagree."
        ),
        "evidence": evidence,
        "traits": [],
        "source": "landing",
    }


def add_flags(state: AgentState, flags: list[dict | None]) -> list[dict]:
    """Store new flags on the state (up to MAX_FLAGS) and return the ones added."""
    added = []
    for flag in flags:
        if flag is None or len(state.consistency_flags) >= MAX_FLAGS:
            continue
        flag = {"id": len(state.consistency_flags) + 1, **flag}
        state.consistency_flags.append(flag)
        added.append(flag)
    return added
