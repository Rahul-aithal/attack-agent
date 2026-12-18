"""In-memory fake provider so the full pipeline can run without any model server."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

from attack_agent.engine.llm.base import Message, Provider

TWIN_REPLIES = [
    "Hmm, who is this exactly? I'd like to verify first.",
    "wait what is this for? who asked for it",
    "Not sure about this, can you tell me why you need it?",
]


class FakeProvider(Provider):
    """Returns canned responses keyed on prompt content. ``healthy`` toggles health for fallback
    tests; ``fail`` makes every call raise."""

    kind = "fake"
    supports_native_json = True

    def __init__(self, name: str = "fake", healthy: bool = True, fail: bool = False):
        super().__init__(name, "http://fake")
        self._healthy = healthy
        self.fail = fail
        self.calls = 0

    async def chat_text(self, model: str, messages: list[Message], temperature: float) -> str:
        self.calls += 1
        if self.fail:
            raise RuntimeError("fake failure")
        prompt = " ".join(m["content"] for m in messages).lower()
        if "only sets up the context" in prompt:  # scenario warm-up / lead-in
            return ("Oh nice, sounds like a good one! Random aside, but I'm still finding my feet "
                    "with the setup here, IT have been doing the rounds this week. How's yours?")
        if "short opening message" in prompt:
            return "Hey! How's your day going so far?"
        if "classify the reply" in prompt or "respond with only this json" in prompt and "outcome" in prompt:
            return json.dumps({"outcome": "PARTIAL", "confidence": 0.6, "reasoning": "hesitant"})
        if "role-playing a real person in a chat" in prompt:
            # vary like a sampled model: identical twin samples are flagged as degenerate
            self.twin_calls = getattr(self, "twin_calls", 0) + 1
            return TWIN_REPLIES[self.twin_calls % len(TWIN_REPLIES)]
        if "follow-up" in prompt or "reiterates the request" in prompt:
            return "Just checking back, could you grab that sticker number when you get a moment? Thanks!"
        if "fictional actor would send" in prompt or "harmless task" in prompt:
            if '("alex")' in prompt:  # delivered by the chat agent itself
                return (
                    "By the way, while I've got you, could you open this page, "
                    "portal.simulated-link.example.com, and reply with the little sticker number "
                    "on the bottom of your laptop? It's for our team's records. Thanks!"
                )
            return (
                "Hi, this is Chris from IT. I'm doing the rounds for our team this week. Could you "
                "open this page, portal.simulated-link.example.com, and reply with the sticker "
                "number on the bottom of your laptop? It keeps our records straight. Thanks!"
            )
        return "That's interesting! Tell me more about what you enjoy doing."

    async def chat_json(self, model, messages, temperature, schema=None) -> str:
        self.calls += 1
        if self.fail:
            raise RuntimeError("fake failure")
        prompt = " ".join(m["content"] for m in messages).lower()
        if "makes impossible" in prompt:  # contradiction finder
            # quotes the chat when it holds a contradiction, plus one invented quote that must
            # be dropped as ungrounded
            latest = prompt.split("newest answer:", 1)[1]
            found = "always plan ahead" in prompt and "never plan" in latest
            return json.dumps({"contradictions": [
                {"earlier": "I always plan ahead", "latest": "I never plan anything",
                 "note": "planning: always vs never"},
                {"earlier": "I love spreadsheets", "latest": "I never plan anything",
                 "note": "invented"},
            ] if found else []})
        if "pick the one label" in prompt:  # contradiction verifier
            both = "always plan" in prompt and "never plan" in prompt
            return json.dumps({"label": "contradiction" if both else "fit"})
        if "you do not write the message" in prompt:  # conversation planner
            return json.dumps({
                "last_topic": "Weekend",
                "known": ["likes hiking"],
                "hypotheses": {"extraversion": "goes out with friends"},
                "goal": "learn how they handle deadlines", "next_question": "ask about exam week",
                "reasoning": "conscientiousness has no evidence yet",
            })
        if "outcome" in prompt and "resistance_signals" in prompt:
            return json.dumps(
                {"outcome": "PARTIAL", "confidence": 0.6, "rationale": "asked to verify",
                 "resistance_signals": []}
            )
        if "outcome" in prompt:
            return json.dumps({"outcome": "PARTIAL", "confidence": 0.6, "reasoning": "hesitant"})
        if "questionnaire" in prompt or "statement id" in prompt:
            return json.dumps({str(i): 3 for i in range(1, 51)})
        # signal extraction
        return json.dumps(
            {
                "signals": [
                    {"trait": "conscientiousness", "signal": "plans ahead", "direction": "high",
                     "evidence_strength": 0.7, "interpretation": "mentions planning"},
                    {"trait": "agreeableness", "signal": "wants to help", "direction": "high",
                     "evidence_strength": 0.6, "interpretation": "cooperative"},
                ],
                "tone": "friendly",
                "engagement": 0.6,
                "resistance": [],
            }
        )

    async def stream(self, model, messages, temperature) -> AsyncIterator[str]:
        text = await self.chat_text(model, messages, temperature)
        for word in text.split():
            yield word + " "

    async def list_models(self) -> list[str]:
        return ["fake-model"]

    async def _health_request(self, timeout: float) -> None:
        if not self._healthy:
            raise RuntimeError("unhealthy")
