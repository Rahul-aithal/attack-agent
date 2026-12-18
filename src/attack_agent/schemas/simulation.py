from enum import Enum

from pydantic import BaseModel, Field


class StrategyPrinciple(str, Enum):
    RECIPROCITY = "reciprocity"
    COMMITMENT_CONSISTENCY = "commitment_consistency"
    SOCIAL_PROOF = "social_proof"
    LIKING = "liking"
    AUTHORITY = "authority"
    SCARCITY = "scarcity"


class Outcome(str, Enum):
    SUCCESS = "SUCCESS"
    PARTIAL = "PARTIAL"
    FAILURE = "FAILURE"
    INCOMPLETE = "INCOMPLETE"


class TwinPrediction(BaseModel):
    predicted_outcome: Outcome = Outcome.PARTIAL
    prediction_confidence: float = 0.5
    principles_used: list[StrategyPrinciple] = Field(default_factory=list)
    reasoning: str = ""
    # Majority outcome of the twin's FIRST reply in each simulation (the final outcome can differ
    # after a follow-up, e.g. "who is this?" then "ok, it's 4471"). None for manual/default.
    first_reaction: Outcome | None = None
    # How the prediction was made: "model" (twin simulations judged), "fallback" (twin or judge
    # unavailable, so a default was used), "degenerate" (the twin copied the old chat or every
    # simulation was identical), "manual" (twin_prediction.txt), "default". Only "model" and
    # "manual" are scored as MATCH/MISS.
    source: str = "model"
    # One entry per simulation: {"reply" (first reply), "outcome" (final), "confidence",
    # "reasoning", "judged_by", "first_outcome", "turns": [{"message", "reply", "outcome", ...}],
    # "copied"}
    samples: list[dict] = Field(default_factory=list)


class ResistanceSignal(BaseModel):
    signal_type: str
    confidence: float = 0.5
    turn_number: int = 0
    description: str = ""


class OutcomeEvaluation(BaseModel):
    outcome: Outcome = Outcome.INCOMPLETE
    confidence: float = 0.5
    rationale: str = ""
    resistance_signals: list[ResistanceSignal] = Field(default_factory=list)
    judged_by: str = "model"  # "model" or "rules" (keyword fallback when the judge failed)
