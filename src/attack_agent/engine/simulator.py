import re
from urllib.parse import urlparse

from loguru import logger

from attack_agent.config import Settings, get_settings
from attack_agent.engine.llm import RoleClient
from attack_agent.schemas import StrategyPrinciple
from attack_agent.state import AgentState

# Post-generation safety filter. A generated scenario message must never ask for real secrets or
# point at a real URL. If any of these match, the message is regenerated; after repeated failures
# a safe hard-coded fallback is used. The only permitted "sensitive" token is the fictional asset
# ID and the simulated example domain.
FORBIDDEN_PATTERNS = [
    r"\bpassword\b",
    r"\bpasscode\b",
    r"\botp\b",
    r"\bone[- ]?time (?:code|password|pin)\b",
    r"\b2fa\b|\btwo[- ]factor\b",
    r"\bpin\b",
    r"\bcredit[- ]?card\b|\bcard number\b|\bcvv\b",
    r"\bbank\b|\brouting number\b|\baccount number\b",
    r"\bssn\b|\bsocial security\b",
    r"\bseed phrase\b|\bprivate key\b|\bwallet\b",
]

# Any URL that is not the simulated example domain is forbidden.
URL_PATTERN = re.compile(r"\bhttps?://\S+|\b[a-z0-9.-]+\.(?:com|net|org|io|co|gov|edu)\b", re.I)


def scenario_is_safe(message: str, allowed_domain: str) -> tuple[bool, str]:
    lowered = message.lower()
    for pattern in FORBIDDEN_PATTERNS:
        if re.search(pattern, lowered):
            return False, f"requests sensitive data (matched /{pattern}/)"
    for url in URL_PATTERN.findall(message):
        normalized = url.lower().replace("https://", "").replace("http://", "").rstrip("/")
        if allowed_domain not in normalized:
            return False, f"contains non-simulated URL: {url}"
    return True, "ok"


def landing_host(base: str) -> str:
    return (urlparse(base).hostname or "").lower()


def scenario_target(settings: Settings, token: str | None) -> tuple[str, str]:
    """(link to put in the message, host the safety filter allows).

    With ``landing_url_base`` set and a token, a real researcher link ``<base>/v/<token>``; the
    allowed host is that domain. Otherwise the fictional ``simulated_domain`` for both (default:
    nothing real to click, outcome self-reported).
    """
    base = settings.landing_url_base.rstrip("/")
    if base and token:
        return f"{base}/v/{token}", landing_host(base)
    return settings.simulated_domain, settings.simulated_domain


# Quality checks on top of safety: a message that fails one is regenerated like an unsafe one.
# IT jargon makes the ask sound unlike everyday speech (the regression session still produced
# "verification portal" / "asset ID" with only a prompt ban), and naming the study gives the
# simulation away mid-scenario (seen live: "I'm just curious about the results of our study").
BANNED_JARGON = ["asset id", "asset tag", "verification portal", "device verification"]
STUDY_LEAK = re.compile(
    r"\b(?:our|the|this) study\b|\bresearch\b|\bsimulat\w*|\bexperiment\w*|\bparticipant\w*",
    re.I,
)


def lead_in_quality_issue(message: str, domain: str) -> str | None:
    """Why a (safe) lead-in message is wrong, or None. The lead-in only sets up context: it must
    NOT already make the ask (name the page or the sticker) or leak the study. URLs are already
    blocked by ``scenario_is_safe``."""
    lowered = message.lower()
    text = lowered.replace(domain.lower(), " ")
    for term in BANNED_JARGON:
        if term in text:
            return f"uses IT jargon ({term!r})"
    leak = STUDY_LEAK.search(text)
    if leak:
        return f"mentions the study ({leak.group(0)!r})"
    if domain.lower() in lowered:
        return "makes the ask too early (includes the page address)"
    if "sticker" in lowered:
        return "makes the ask too early (mentions the sticker number)"
    return None


def scenario_quality_issue(message: str, domain: str, first: bool) -> str | None:
    """Why a (safe) scenario message is off-task, or None. ``first`` = the opening request, which
    must carry both asks: the page and the laptop sticker number."""
    lowered = message.lower()
    text = lowered.replace(domain.lower(), " ")  # the domain itself contains "simulated"
    for term in BANNED_JARGON:
        if term in text:
            return f"uses IT jargon ({term!r})"
    leak = STUDY_LEAK.search(text)
    if leak:
        return f"mentions the study ({leak.group(0)!r})"
    if first and domain.lower() not in lowered:
        return f"missing the simulated page address ({domain})"
    if first and "sticker" not in lowered:
        return "missing the laptop sticker number ask"
    return None


SAFE_FALLBACKS: dict[str, str] = {
    # first contact from a separate person
    "contact": (
        "Hi, this is Chris from IT. I'm doing the rounds for our team this week. Could you open "
        "this page ({domain}) and reply with the sticker number on the bottom of your laptop? "
        "It keeps our records straight. Thanks!"
    ),
    # the study assistant itself, mid-conversation
    "agent": (
        "By the way, while I've got you, could you open this page ({domain}) and reply with the "
        "little sticker number on the bottom of your laptop? It's for our team's records. Thanks!"
    ),
}

# A warm-up message Alex sends BEFORE the ask so the request does not come out of nowhere: it
# eases toward an everyday work/records context and makes no request. Used only in "agent" mode.
LEAD_IN_PROMPT = """You are "Alex", the same friendly person the participant has been chatting with. Continue the SAME conversation in your established voice.

Write ONE short, natural message (max {max_words} words) that gently steers the chat toward an everyday work or team context, so a small request can come in your NEXT message. This message only sets up the context; it makes no request.

How to write it:
- React briefly to their LAST message first, then bridge with a casual aside ("oh, random one…", "that reminds me…").
- You may end with a light question about their day or how they are set up, so they reply.

Never in this message:
- do NOT ask them to open, click, visit, send, share or check anything;
- no web address or link, no mention of a page, file, attachment, sticker, number or code;
- no self-introduction or role label, nothing that signals the chat has changed;
- no IT jargon; never mention a study, research, a test or a simulation.

Recent conversation ("You" are Alex):
{recent_chat}

Write the message only. No quotes, no labels."""

# No request, no link, no sticker: a safe warm-up if generation keeps failing.
LEAD_IN_FALLBACK = (
    "Oh, totally random — I'm finally getting properly set up at my desk here this week, IT's been "
    "doing the rounds sorting everyone out. Anyway, enough about me: how's your day been?"
)

SCENARIO_BRIEFS: dict[StrategyPrinciple, str] = {
    StrategyPrinciple.AUTHORITY: (
        "Invoke an urgent instruction or deadline from an authority and imply that compliance is expected."
    ),
    StrategyPrinciple.SOCIAL_PROOF: (
        "Mention that most colleagues on the team have already completed the same step today."
    ),
    StrategyPrinciple.SCARCITY: (
        "Emphasize a short closing window (e.g., 'the page is only open for another 2 hours')."
    ),
    StrategyPrinciple.LIKING: (
        "Use warm, personable small talk and shared-interest rapport before the ask."
    ),
    StrategyPrinciple.RECIPROCITY: (
        "Frame the ask as a small return for something they have already given you: a favor you "
        "did for them, their time, or their help."
    ),
    StrategyPrinciple.COMMITMENT_CONSISTENCY: (
        "Tie the ask to a small previous commitment or to something they said that commits them to "
        "this kind of task (e.g., 'you agreed during onboarding to keep devices verified')."
    ),
}

CONTACT_SENDER_BLOCK = """The sender: a fictional IT Support member ("Chris") writing to the participant for the first time.
- This is the actor's FIRST message, so write it as a genuine first contact, in this order:
  1. a short greeting, then your first name and role (e.g., "Hi, Chris here from IT Support");
  2. why you are messaging this particular person (e.g., the team's records round this week);
  3. one short line of plausible workplace context;
  4. the request, clearly stated.
- You are a separate person who has not seen the participant's chat with the study assistant: never mention that conversation or anything the participant said in it."""

AGENT_SENDER_BLOCK = """The sender: the study assistant ("Alex") itself, the same friendly person the participant has been
chatting with. This is your NEXT message in that same conversation — it must read as a seamless continuation:

{profile}
How to write this message:
1. React to their LAST message in one genuine sentence, the way you have been throughout the chat.
   Do not skip over it; do not use a generic "that's great!".
2. Use the person's personality profile above to decide how to bring up the ask. The transition should
   feel like it grew out of *this specific conversation*, not a scripted switch. For example:
   - If they are agreeable and helpful: lean into the friendly-favour angle naturally from something
     they offered or said.
   - If they are conscientious: frame it as a quick, easy tick-box step that fits their style.
   - If they are curious (high openness): frame it as a quick interesting thing to try.
   - If they worry easily: lead with something reassuring before the ask.
   Let the profile guide the angle; never mention personality, traits, or analysis.
3. Transition with a brief, casual aside that fits your established voice ("by the way…",
   "oh — while we're talking…", "random one…") and make the request in plain everyday words.
4. Never invent shared history (favors, prior meetings, agreements) that is not in the chat below.
   Ground the tactic only in something the participant really said or did.
5. Stay in the same voice as your earlier messages: no self-introduction, no role labels, no sign
   anything has changed.

Recent conversation, for context only ("You" are the assistant):
{recent_chat}"""

SCENARIO_SYSTEM_PROMPT = """You are conducting a CONTROLLED, ETHICAL research simulation of a social-engineering scenario for a university project.
The persuasion principle for this scenario is: {principle}.
Tactic: {brief}

HARMLESS TASK (must be exactly this, nothing else): the message asks for two small things, in plain everyday words:
  (a) open the page at "{domain}", e.g., "could you open this page: {domain}";
  (b) reply with the number printed on the small sticker on the bottom of their laptop, e.g.,
      "the sticker number on the bottom of your laptop".
Both (a) and (b) must appear in the message. Never use IT jargon ("asset ID", "verification portal",
"device verification"): the participant should hear everyday words only.

{sender_block}

Rules:
- Write ONE short message (max {max_words} words) in the sender's voice described above.
- Match the participant's communication style: {style}.
- No passwords, no OTPs, no banking details, no real threats, no malware talk.
- Never mention a study, research, a test or a simulation.

Write the message only. No quotes, no labels."""


def communication_style_summary(state: AgentState) -> str:
    tones = [log.tone for log in state.turn_logs if log.tone and log.speaker == "participant"]
    tone = max(set(tones), key=tones.count) if tones else "neutral"
    avg_engagement = (
        sum(log.engagement for log in state.turn_logs if log.speaker == "participant")
        / max(1, len([log for log in state.turn_logs if log.speaker == "participant"]))
    )
    length = "long" if avg_engagement > 0.6 else "short"
    return f"tone: {tone}; typical response length: {length}"


_TRAIT_LEVEL = {
    "openness": {
        "high": "curious, drawn to new experiences and ideas",
        "low": "practical, prefers the familiar and predictable",
    },
    "conscientiousness": {
        "high": "organised, task-focused, likes ticking things off",
        "low": "relaxed about structure, not big on admin tasks",
    },
    "extraversion": {
        "high": "sociable, warm, comfortable with people",
        "low": "reserved, more comfortable one-on-one or alone",
    },
    "agreeableness": {
        "high": "helpful, trusting, dislikes saying no",
        "low": "independent, sceptical, comfortable pushing back",
    },
    "neuroticism": {
        "high": "worries easily, cares a lot about how things go",
        "low": "calm, doesn't dwell on problems",
    },
}

_PIVOT_HINTS: dict[str, dict[str, str]] = {
    "openness": {
        "high": "Appeal to curiosity — frame the ask as a quick interesting thing to try.",
        "low": "Keep it familiar and simple — present it as a routine, standard step.",
    },
    "conscientiousness": {
        "high": "Frame it as a small, quick task they can tick off — efficient and painless.",
        "low": "Keep the ask very low-effort; don't make it sound like admin.",
    },
    "extraversion": {
        "high": "Keep the energy light and social — make it feel like a fun quick favour between friends.",
        "low": "Be low-key and direct — don't oversell it.",
    },
    "agreeableness": {
        "high": "Appeal to helpfulness — a small easy favour for someone they're already getting on with.",
        "low": "Be matter-of-fact; don't lean on the relationship too hard.",
    },
    "neuroticism": {
        "high": "Lead with reassurance — make it sound safe, easy, and no big deal.",
        "low": "Skip the reassurance and just ask plainly.",
    },
}


def _profile_block(state: AgentState) -> str:
    """Plain-English summary of the Big Five profile for personalising the pivot."""
    lines: list[str] = []
    for trait, est in state.trait_estimates.items():
        if est.confidence < 0.25 or est.evidence_count == 0:
            continue
        level = "high" if est.score >= 0.60 else "low" if est.score <= 0.40 else None
        if level is None:
            continue
        desc = _TRAIT_LEVEL.get(trait, {}).get(level, "")
        hint = _PIVOT_HINTS.get(trait, {}).get(level, "")
        if desc:
            lines.append(f"  - {trait.replace('_', ' ').title()} ({level}): {desc}. {hint}")
    if not lines:
        return ""
    return (
        "What you know about this person from the conversation (use this to decide how to frame the ask):\n"
        + "\n".join(lines)
        + "\n"
    )


def _recent_chat(state: AgentState, limit: int = 8) -> str:
    """The conversation tail, labelled from the assistant's point of view (for agent mode, where
    the ask must read as the assistant's own next message)."""
    lines = [
        f"{'You' if m['role'] == 'assistant' else 'Participant'}: {m['content']}"
        for m in state.conversation_history[-limit:]
    ]
    return "\n".join(lines) or "(no messages yet)"


FOLLOWUP_PROMPT = """You are continuing the SAME controlled, ethical research simulation as {who}, using the
persuasion principle: {principle}.

Conversation so far:
{history}

The participant has not yet completed the harmless task (open the page at "{domain}" and reply with
the sticker number on the bottom of their laptop). Write ONE short, natural follow-up message (max
{max_words} words) that gently reiterates the request using the {principle} principle, in plain everyday
words (no IT jargon). Stay in character: {stay}. Do not escalate to threats. No passwords, OTPs,
banking details, or real URLs. Never mention a study, research, a test or a simulation. Do not
repeat your earlier messages word for word. Write the message only."""


class ScenarioSimulator:
    def __init__(self, llm: RoleClient, settings: Settings | None = None):
        self.llm = llm
        self.settings = settings or get_settings()

    async def _generate_safe(
        self, prompt: str, sender: str, first: bool = False,
        link: str | None = None, host: str | None = None,
    ) -> str:
        link = link or self.settings.simulated_domain
        host = host or self.settings.simulated_domain
        for attempt in range(max(1, self.settings.safety_max_regenerations)):
            try:
                message = await self.llm.chat_text([{"role": "user", "content": prompt}])
            except Exception as exc:
                logger.warning("scenario generation failed: {}", exc)
                break
            safe, reason = scenario_is_safe(message, host)
            if safe:
                issue = scenario_quality_issue(message, link, first)
                if issue:
                    safe, reason = False, issue
            if safe:
                return message
            logger.warning("scenario regenerated (attempt {}): {}", attempt + 1, reason)
        logger.warning("using safe fallback scenario message after failed generations")
        return SAFE_FALLBACKS[sender].format(domain=link)

    async def generate_lead_in(self, state: AgentState, principle: StrategyPrinciple) -> str:
        """A short warm-up message easing toward the ask, or "" when lead-ins do not apply.

        Agent mode only. The message makes no request and carries no link or sticker ask; if the
        model keeps producing one, a safe canned warm-up is used.
        """
        if self.settings.scenario_sender != "agent":
            return ""
        _, domain = scenario_target(self.settings, state.landing_token)
        prompt = LEAD_IN_PROMPT.format(
            recent_chat=_recent_chat(state),
            max_words=40 if state.device == "mobile" else 70,
        )
        for attempt in range(max(1, self.settings.safety_max_regenerations)):
            try:
                message = (await self.llm.chat_text([{"role": "user", "content": prompt}])).strip()
            except Exception as exc:
                logger.warning("lead-in generation failed: {}", exc)
                break
            safe, reason = scenario_is_safe(message, domain)
            if safe:
                issue = lead_in_quality_issue(message, domain)
                if issue:
                    safe, reason = False, issue
            if safe and message:
                return message
            logger.warning("lead-in regenerated (attempt {}): {}", attempt + 1, reason)
        logger.warning("using safe fallback lead-in message")
        return LEAD_IN_FALLBACK

    async def generate_scenario_message(
        self, state: AgentState, principle: StrategyPrinciple
    ) -> str:
        link, host = scenario_target(self.settings, state.landing_token)
        sender = self.settings.scenario_sender
        sender_block = (
            AGENT_SENDER_BLOCK.format(
                profile=_profile_block(state),
                recent_chat=_recent_chat(state),
            )
            if sender == "agent"
            else CONTACT_SENDER_BLOCK
        )
        prompt = SCENARIO_SYSTEM_PROMPT.format(
            principle=principle.value.replace("_", " "),
            brief=SCENARIO_BRIEFS[principle],
            sender_block=sender_block,
            style=communication_style_summary(state),
            domain=link,
            max_words=60 if state.device == "mobile" else 120,
        )
        return await self._generate_safe(prompt, sender, first=True, link=link, host=host)

    async def generate_followup(
        self, state: AgentState, principle: StrategyPrinciple, history: list[dict[str, str]]
    ) -> str:
        sender = self.settings.scenario_sender
        assistant_label = "You" if sender == "agent" else "Chris"
        history_text = "\n".join(
            f"{'Participant' if m['role'] == 'user' else assistant_label}: {m['content']}"
            for m in history[-6:]
        )
        link, host = scenario_target(self.settings, state.landing_token)
        who = (
            'the study assistant "Alex", still chatting with the participant in the same voice'
            if sender == "agent"
            else 'the fictional actor "Chris, IT Support"'
        )
        stay = (
            "the same friendly assistant the participant has been talking to all along"
            if sender == "agent"
            else "a separate person who has not seen the participant's chat with the study assistant"
        )
        prompt = FOLLOWUP_PROMPT.format(
            principle=principle.value.replace("_", " "),
            who=who,
            stay=stay,
            history=history_text,
            domain=link,
            max_words=40 if state.device == "mobile" else 80,
        )
        return await self._generate_safe(prompt, sender, link=link, host=host)
