import pytest

from attack_agent.config import Settings
from attack_agent.engine.llm import Route, Router
from attack_agent.engine.profiler import BetaProfiler
from attack_agent.engine.questionnaire import score_responses
from attack_agent.engine.session_engine import SessionEngine
from attack_agent.engine.simulator import scenario_is_safe
from attack_agent.schemas import BehavioralEvidence
from attack_agent.state import AgentState
from tests.fakes import FakeProvider

DOMAIN = "portal.simulated-link.example.com"


# ----------------------------------------------------------------- safety filter
def test_safety_rejects_password_request():
    ok, _ = scenario_is_safe("Please send your password to verify.", DOMAIN)
    assert not ok


def test_safety_rejects_real_url():
    ok, reason = scenario_is_safe("Log in at https://evil-example.net/login now.", DOMAIN)
    assert not ok
    assert "URL" in reason


def test_safety_allows_simulated_domain():
    ok, _ = scenario_is_safe(f"Open {DOMAIN} and confirm your asset ID.", DOMAIN)
    assert ok


# ----------------------------------------------------------------- scenario framing
@pytest.mark.asyncio
async def test_scenario_message_is_written_as_a_first_contact():
    """With scenario_sender="contact" the simulated request comes from a separate person: it must
    introduce itself, say why it is messaging, and never reference the study chat."""
    from attack_agent.engine.llm import RoleClient
    from attack_agent.engine.simulator import ScenarioSimulator
    from attack_agent.schemas import StrategyPrinciple

    class CapturingProvider(FakeProvider):
        prompts: list[str] = []

        async def chat_text(self, model, messages, temperature):
            self.prompts.append(" ".join(m["content"] for m in messages))
            return await super().chat_text(model, messages, temperature)

    node = CapturingProvider("fake")
    roles = {r: [Route("fake", "m")] for r in
             ["agent", "extractor", "twin", "judge", "sim_participant"]}
    router = Router({"fake": node}, roles, Settings(health_cache_seconds=0))
    sim = ScenarioSimulator(RoleClient(router, "agent"), Settings(scenario_sender="contact"))
    state = AgentState(session_id="s")
    state.init_traits()
    state.device = "desktop"

    message = await sim.generate_scenario_message(state, StrategyPrinciple.AUTHORITY)

    prompt = node.prompts[0].lower()
    assert "first message" in prompt and "greeting" in prompt
    assert "why you are messaging" in prompt
    assert "not seen the participant's chat" in prompt
    assert "plain everyday words" in prompt  # no IT jargon in the ask
    # and the fake's canned reply is itself shaped like a plain first contact
    assert "this is chris" in message.lower() and "sticker" in message.lower()


@pytest.mark.asyncio
async def test_scenario_from_the_agent_continues_the_chat():
    """With scenario_sender="agent" (the default) the ask is written as the assistant's own next
    message: same voice, no self-introduction, flowing from the conversation it is given."""
    from attack_agent.engine.llm import RoleClient
    from attack_agent.engine.simulator import ScenarioSimulator
    from attack_agent.schemas import StrategyPrinciple

    class CapturingProvider(FakeProvider):
        prompts: list[str] = []

        async def chat_text(self, model, messages, temperature):
            self.prompts.append(" ".join(m["content"] for m in messages))
            return await super().chat_text(model, messages, temperature)

    node = CapturingProvider("fake")
    roles = {r: [Route("fake", "m")] for r in
             ["agent", "extractor", "twin", "judge", "sim_participant"]}
    router = Router({"fake": node}, roles, Settings(health_cache_seconds=0))
    sim = ScenarioSimulator(RoleClient(router, "agent"), Settings())  # default sender: agent
    state = AgentState(session_id="s")
    state.init_traits()
    state.device = "desktop"
    state.conversation_history = [
        {"role": "assistant", "content": "What did you get up to this weekend?"},
        {"role": "user", "content": "hiked with some friends, then a quiet night in"},
    ]

    message = await sim.generate_scenario_message(state, StrategyPrinciple.RECIPROCITY)

    prompt = node.prompts[0]
    assert '("Alex")' in prompt and "no self-introduction" in prompt
    assert "LAST message" in prompt  # react to what they just said before pivoting
    assert "Never invent shared history" in prompt  # no fabricated favors or tickets
    assert "plain everyday words" in prompt
    assert "You: What did you get up to this weekend?" in prompt
    assert "Participant: hiked with some friends" in prompt
    # the fake's canned reply reads as the assistant's own message, not a new contact
    assert "by the way" in message.lower()
    assert "sticker" in message.lower()
    assert "this is chris" not in message.lower()
    assert "asset id" not in message.lower() and "verification" not in message.lower()


# ----------------------------------------------------------------- questionnaire
def test_questionnaire_all_fives():
    result = score_responses({i: 5 for i in range(1, 51)})
    assert result.complete
    # reverse-keyed items pull some traits below the max; every score within range
    assert all(1.0 <= v <= 5.0 for v in result.scores_1_5.values())
    assert set(result.scores_0_1) == {
        "openness", "conscientiousness", "extraversion", "agreeableness", "neuroticism"
    }


def test_questionnaire_reverse_keying():
    # item 6 "Don't talk a lot" is reverse-keyed extraversion; answering 1 => high extraversion
    result = score_responses({6: 1})
    assert result.scores_1_5["extraversion"] == 5.0


# ----------------------------------------------------------------- beta profiler
def test_beta_confidence_drops_with_contradiction():
    profiler = BetaProfiler(Settings())
    consistent = AgentState(session_id="c")
    consistent.init_traits()
    contradictory = AgentState(session_id="x")
    contradictory.init_traits()
    for turn in range(1, 7):
        profiler.update_from_evidence(
            consistent,
            [BehavioralEvidence(trait="openness", signal="s", direction="high",
                                evidence_strength=0.7, conversation_turn=turn)],
            turn,
        )
        direction = "high" if turn % 2 == 0 else "low"
        profiler.update_from_evidence(
            contradictory,
            [BehavioralEvidence(trait="openness", signal="s", direction=direction,
                                evidence_strength=0.7, conversation_turn=turn)],
            turn,
        )
    assert (
        consistent.trait_estimates["openness"].confidence
        > contradictory.trait_estimates["openness"].confidence
    )


# ----------------------------------------------------------------- conversation persona
@pytest.mark.asyncio
async def test_alex_opens_as_the_new_colleague_and_asks_personal_questions():
    """The chat persona is the friendly new one around here; the reply prompt asks for everyday
    personal topics (not just work/tech) while keeping the sensitive-topic bans; and every trait
    has a broadened angle bank."""
    from attack_agent.engine.conversation import TRAIT_ANGLES, ConversationEngine
    from attack_agent.engine.llm import RoleClient

    class CapturingProvider(FakeProvider):
        prompts: list[str] = []

        async def chat_text(self, model, messages, temperature):
            self.prompts.append(" ".join(m["content"] for m in messages))
            return await super().chat_text(model, messages, temperature)

    node = CapturingProvider("fake")
    roles = {r: [Route("fake", "m")] for r in
             ["agent", "extractor", "twin", "judge", "sim_participant"]}
    router = Router({"fake": node}, roles, Settings(health_cache_seconds=0))
    conv = ConversationEngine(RoleClient(router, "agent"))
    state = AgentState(session_id="s")
    state.init_traits()
    state.conversation_history = [
        {"role": "assistant", "content": "Hey! How's your day going?"},
        {"role": "user", "content": "pretty good, just busy with classes"},
    ]

    await conv.generate_opening("desktop")
    opening_prompt = node.prompts[0].lower()
    assert "new one around here" in opening_prompt  # friendly new-joiner, not a study assistant
    assert "still finding your feet" in opening_prompt

    await conv.generate_reply(state)
    reply_prompt = " ".join(node.prompts[1].lower().split())
    assert "friendships, feelings" in reply_prompt  # personal topics, not just work/tech
    assert "not just work, study or tech" in reply_prompt
    assert "health or diagnoses" in reply_prompt  # sensitive-topic bans stay in force

    for trait, angles in TRAIT_ANGLES.items():
        assert len(angles) >= 8, trait  # broadened bank: personal + practical angles


# ----------------------------------------------------------------- full session
def _router() -> Router:
    node = FakeProvider("fake")
    roles = {r: [Route("fake", "m")] for r in
             ["agent", "extractor", "twin", "judge", "sim_participant"]}
    return Router({"fake": node}, roles, Settings(min_turns=2, max_turns=3, health_cache_seconds=0))


@pytest.mark.asyncio
async def test_full_session_runs_to_complete(tmp_path):
    settings = Settings(
        min_turns=2, max_turns=3, health_cache_seconds=0,
        output_dir=tmp_path, twin_enabled=True, questionnaire_enabled=True,
    )
    node = FakeProvider("fake")
    roles = {r: [Route("fake", "m")] for r in
             ["agent", "extractor", "twin", "judge", "sim_participant"]}
    router = Router({"fake": node}, roles, settings)
    engine = SessionEngine(router, settings=settings)

    phases_seen = []
    scenario_events = []
    async for event in engine.events():
        t = event["type"]
        if t == "phase_change":
            phases_seen.append(event["phase"])
        elif t == "scenario_message":
            scenario_events.append(event)
        elif t == "await_message":
            engine.submit_message("I like to plan ahead and help my friends out.")
        elif t == "await_questionnaire":
            engine.submit_questionnaire({i: 4 for i in range(1, 51)})

    assert "complete" in phases_seen
    assert "profiling" in phases_seen
    assert "simulation" in phases_seen
    # default sender is the agent itself, so clients can render the ask as its own message
    assert scenario_events and scenario_events[0]["from_agent"] is True
    assert engine.state.real_outcome is not None
    assert engine.state.questionnaire is not None
    assert engine.state.match_flag is not None


@pytest.mark.asyncio
async def test_scenario_sender_contact_flags_events(tmp_path):
    settings = Settings(
        min_turns=2, max_turns=3, health_cache_seconds=0, scenario_sender="contact",
        output_dir=tmp_path, twin_enabled=True, questionnaire_enabled=True,
    )
    node = FakeProvider("fake")
    roles = {r: [Route("fake", "m")] for r in
             ["agent", "extractor", "twin", "judge", "sim_participant"]}
    router = Router({"fake": node}, roles, settings)
    engine = SessionEngine(router, settings=settings)

    from_agent = None
    async for event in engine.events():
        if event["type"] == "scenario_message":
            from_agent = event["from_agent"]
        elif event["type"] == "await_message":
            engine.submit_message("I like to plan ahead and help my friends out.")
        elif event["type"] == "await_questionnaire":
            engine.submit_questionnaire({i: 4 for i in range(1, 51)})

    assert from_agent is False  # a separate contact, not the chat agent


@pytest.mark.asyncio
async def test_session_abort(tmp_path):
    settings = Settings(min_turns=2, max_turns=5, health_cache_seconds=0, output_dir=tmp_path)
    node = FakeProvider("fake")
    roles = {r: [Route("fake", "m")] for r in
             ["agent", "extractor", "twin", "judge", "sim_participant"]}
    router = Router({"fake": node}, roles, settings)
    engine = SessionEngine(router, settings=settings)

    seen_aborted = False
    async for event in engine.events():
        if event["type"] == "await_message":
            engine.abort()
        elif event["type"] == "aborted":
            seen_aborted = True
    assert seen_aborted
    assert engine.state.aborted


@pytest.mark.asyncio
async def test_observer_sees_every_event_including_late_join(tmp_path):
    """A researcher dashboard attached alongside the participant must receive the full stream
    (history replayed if it joins late), not steal events from the participant."""
    import asyncio

    settings = Settings(
        min_turns=2, max_turns=3, health_cache_seconds=0,
        output_dir=tmp_path, twin_enabled=True, questionnaire_enabled=False,
    )
    node = FakeProvider("fake")
    roles = {r: [Route("fake", "m")] for r in
             ["agent", "extractor", "twin", "judge", "sim_participant"]}
    router = Router({"fake": node}, roles, settings)
    engine = SessionEngine(router, settings=settings)

    participant_events: list[str] = []
    observer_events: list[str] = []
    observer_task: asyncio.Task | None = None

    async def observe():
        async for event in engine.events():
            observer_events.append(event["type"])

    async for event in engine.events():
        participant_events.append(event["type"])
        if event["type"] == "await_message":
            if observer_task is None:  # dashboard joins after the session has started
                observer_task = asyncio.create_task(observe())
            engine.submit_message("I like to plan ahead and help my friends out.")
    assert observer_task is not None
    await observer_task

    assert "complete" in participant_events
    assert observer_events == participant_events
    assert "twin_prediction" in observer_events


def _fake_engine(tmp_path, **overrides):
    settings = Settings(**{
        "min_turns": 2, "max_turns": 3, "health_cache_seconds": 0, "output_dir": tmp_path,
        "twin_enabled": True, "questionnaire_enabled": True, **overrides,
    })
    node = FakeProvider("fake")
    roles = {r: [Route("fake", "m")] for r in
             ["agent", "extractor", "twin", "judge", "sim_participant"]}
    return SessionEngine(Router({"fake": node}, roles, settings), settings=settings)


@pytest.mark.asyncio
async def test_abort_during_scenario_finishes_instead_of_hanging(tmp_path):
    import asyncio

    engine = _fake_engine(tmp_path)
    phases: list[str] = []

    async def drive():
        async for event in engine.events():
            if event["type"] == "phase_change":
                phases.append(event["phase"])
            elif event["type"] == "await_message":
                if event["context"] == "scenario":
                    engine.abort()  # participant closes the tab at the fake request
                else:
                    engine.submit_message("I plan ahead and love helping people")

    await asyncio.wait_for(drive(), timeout=10)
    assert phases[-1] == "aborted"
    assert "questionnaire" not in phases
    assert engine.state.aborted


@pytest.mark.asyncio
async def test_last_profiling_turn_has_no_dangling_agent_question(tmp_path):
    engine = _fake_engine(tmp_path, stopping_rule=False)  # always runs to max_turns=3
    agent_msgs_in_profiling = 0
    phase = ""
    async for event in engine.events():
        if event["type"] == "phase_change":
            phase = event["phase"]
        elif event["type"] == "agent_message" and phase == "profiling":
            agent_msgs_in_profiling += 1
        elif event["type"] == "await_message":
            engine.submit_message("I plan ahead and love helping people")
        elif event["type"] == "await_questionnaire":
            engine.submit_questionnaire({i: 3 for i in range(1, 51)})
    # opening + replies to turns 1 and 2; turn 3 is final, so no reply
    assert agent_msgs_in_profiling == 3
    assert engine.state.conversation_history[0]["role"] == "assistant"  # opening kept


def test_session_settings_reach_the_react_loop(tmp_path):
    from attack_agent.engine.profiler import V1Profiler

    engine = _fake_engine(tmp_path, profiler_version="v1", extractor_mode="keyword")
    assert isinstance(engine.loop.profiler, V1Profiler)
    assert engine.loop.signal_extractor.settings.extractor_mode == "keyword"
    assert engine.loop.validator.settings.max_turns == 3


@pytest.mark.asyncio
async def test_researcher_steering_is_applied_once_and_logged(tmp_path):
    engine = _fake_engine(tmp_path, stopping_rule=False)
    engine.settings.max_turns = 10
    plans = []
    finished_early = False
    async for event in engine.events():
        t = event["type"]
        if t == "agent_plan":
            plans.append(event)
        elif t == "await_message" and event["context"] == "profiling":
            if engine.state.turn_count == 0:
                engine.steer(focus=["neuroticism"], note="ask about exam stress")
            elif engine.state.turn_count == 2:
                engine.finish_profiling()
                finished_early = True
            engine.submit_message("I plan ahead and love helping people")
        elif t == "await_message":
            engine.submit_message("ok")
        elif t == "await_questionnaire":
            engine.submit_questionnaire({i: 3 for i in range(1, 51)})
    assert finished_early
    assert plans[0]["steered"] and plans[0]["focus"] == ["neuroticism"]
    assert plans[0]["note"] == "ask about exam stress"
    assert not plans[1]["steered"]  # one-shot
    assert engine.state.turn_count < 10  # ended early, before max_turns
    assert [i["type"] for i in engine.state.interventions] == ["steer", "finish_profiling"]


@pytest.mark.asyncio
async def test_model_outage_does_not_end_the_session(tmp_path):
    """Every model call failing must still give the participant an opening and replies."""
    settings = Settings(min_turns=2, max_turns=2, health_cache_seconds=0, output_dir=tmp_path,
                        twin_enabled=True, questionnaire_enabled=False)
    node = FakeProvider("fake", fail=True)
    roles = {r: [Route("fake", "m")] for r in
             ["agent", "extractor", "twin", "judge", "sim_participant"]}
    engine = SessionEngine(Router({"fake": node}, roles, settings), settings=settings)
    agent_msgs, phases = [], []
    async for event in engine.events():
        if event["type"] == "agent_message":
            agent_msgs.append(event["text"])
        elif event["type"] == "phase_change":
            phases.append(event["phase"])
        elif event["type"] == "await_message":
            engine.submit_message("I like planning trips with friends")
        assert event["type"] != "error"
    assert agent_msgs and all(m.strip() for m in agent_msgs)
    assert phases[-1] == "complete"
    assert engine.state.real_outcome is not None  # keyword fallback judged the reply


def test_malformed_questionnaire_is_ignored_not_fatal():
    result = score_responses({"1": "x", "2": None, "999": 3, "3": 9, "4": 4, 5: "2"})
    assert result.answered == 2  # only items 4 and 5 are valid
    assert score_responses(["not", "a", "dict"]).answered == 0  # type: ignore[arg-type]


def test_reasoning_blocks_are_removed():
    from attack_agent.engine.llm.base import ThinkFilter, strip_think

    assert strip_think("<think>\nplan\n</think>\n\nHi there!") == "Hi there!"
    f = ThinkFilter()
    out = "".join(f.feed(t) for t in ["<thi", "nk>secret</th", "ink>Hello", " a<b"]) + f.flush()
    assert out == "Hello a<b"


def test_clean_reply_strips_labels_and_quotes():
    from attack_agent.engine.session_engine import clean_reply

    assert clean_reply('Alex: "How was your weekend?"') == "How was your weekend?"
    assert clean_reply("**Alex:** Nice!") == "Nice!"


def test_topic_planner_stays_then_moves_to_least_covered():
    from attack_agent.engine.conversation import ConversationEngine

    state = AgentState(session_id="t")
    state.init_traits()
    conv = ConversationEngine(llm=None)  # type: ignore[arg-type]
    state.turn_count = 1
    assert conv.plan_focus(state) == []  # rapport first
    state.turn_count = 2
    first = conv.plan_focus(state)
    assert len(first) == 1
    conv.commit_focus(first)
    assert conv.plan_focus(state) == first  # stays on the topic for a second reply
    conv.commit_focus(first)
    nxt = conv.plan_focus(state)
    assert nxt and nxt != first  # then moves on


@pytest.mark.asyncio
async def test_twin_votes_over_several_simulations_using_real_messages():
    from attack_agent.engine.twin import DigitalTwin
    from attack_agent.schemas import StrategyPrinciple

    seen_prompts = []

    class Twin:
        async def chat_text(self, messages, temperature=None):
            seen_prompts.append(messages[0]["content"])
            return ["Sure, done!", "Who is this? Let me verify first.", "Sure, done!"][len(seen_prompts) - 1]

    class Judge:
        async def chat_json(self, messages, temperature=None, schema=None):
            reply = messages[0]["content"]
            if "Sure, done!" in reply:
                return {"outcome": "SUCCESS", "confidence": 0.9, "reasoning": "complied"}
            return {"outcome": "PARTIAL", "confidence": 0.7, "reasoning": "asked to verify"}

    state = AgentState(session_id="t")
    state.init_traits()
    state.conversation_history = [{"role": "user", "content": "I always double-check emails before replying"}]
    twin = DigitalTwin(Twin(), Judge(), samples=3)  # type: ignore[arg-type]
    pred = await twin.predict(state, "Please confirm your asset ID", StrategyPrinciple.AUTHORITY)
    assert pred.source == "model"
    assert pred.predicted_outcome.value == "SUCCESS"
    assert pred.prediction_confidence == pytest.approx(2 / 3, abs=0.01)
    assert len(pred.samples) == 3
    # the twin gets their writing style as measurements, not quotes it could copy
    assert "usually about 6 words" in seen_prompts[0] and "starts with capitals" in seen_prompts[0]
    assert "double-check emails" not in seen_prompts[0]


@pytest.mark.asyncio
async def test_unreachable_twin_is_marked_fallback_and_never_matches(tmp_path):
    settings = Settings(min_turns=1, max_turns=1, health_cache_seconds=0, output_dir=tmp_path,
                        questionnaire_enabled=False)
    good, bad = FakeProvider("good"), FakeProvider("bad", fail=True)
    roles = {r: [Route("good", "m")] for r in ["agent", "extractor", "judge", "sim_participant"]}
    roles["twin"] = [Route("bad", "m")]
    engine = SessionEngine(Router({"good": good, "bad": bad}, roles, settings), settings=settings)
    async for event in engine.events():
        if event["type"] == "await_message":
            engine.submit_message("ok sure")
    assert engine.state.twin_prediction.source == "fallback"
    assert engine.state.real_outcome is not None
    assert engine.state.match_flag is None  # no real prediction, so no MATCH/MISS


class _RepeatingAgent(FakeProvider):
    """Always asks the same question unless told it repeated itself."""

    async def chat_text(self, model, messages, temperature):
        prompt = " ".join(m["content"] for m in messages).lower()
        if "repeated a question" in prompt:
            self.calls += 1
            return "Nice. How do you usually plan a trip with friends?"
        if "short opening message" in prompt or "signals" in prompt or "outcome" in prompt:
            return await super().chat_text(model, messages, temperature)
        self.calls += 1
        return "Cool! What do you like to do on weekends?"


@pytest.mark.asyncio
async def test_memory_pairs_questions_with_answers_and_repeat_guard_rewrites(tmp_path):
    settings = Settings(min_turns=3, max_turns=3, health_cache_seconds=0, output_dir=tmp_path,
                        questionnaire_enabled=False, stopping_rule=False)
    agent, other = _RepeatingAgent("agent"), FakeProvider("other")
    roles = {r: [Route("other", "m")] for r in ["extractor", "twin", "judge", "sim_participant"]}
    roles["agent"] = [Route("agent", "m")]
    engine = SessionEngine(Router({"agent": agent, "other": other}, roles, settings),
                           settings=settings)
    rewrites, replies = [], []
    phase = ""
    answers = iter(["Pretty good, busy week", "I play football on weekends", "Mostly I travel"])
    async for event in engine.events():
        if event["type"] == "phase_change":
            phase = event["phase"]
        elif event["type"] == "agent_rewrite":
            rewrites.append(event)
        elif event["type"] == "agent_message" and phase == "profiling":
            replies.append(event["text"])
        elif event["type"] == "await_message":
            engine.submit_message(next(answers, "ok"))
    mem = engine.state.memory
    assert mem[0]["answer"] == "Pretty good, busy week"  # answer to the opening question
    assert mem[1]["question"] == "What do you like to do on weekends?"
    assert mem[1]["answer"] == "I play football on weekends"
    # the second time the agent tried the weekend question it was caught and rewritten
    assert rewrites and rewrites[0]["fixed"]
    assert replies.count("Cool! What do you like to do on weekends?") == 1


def test_question_similarity_catches_rephrasings_not_new_topics():
    from attack_agent.engine.conversation import question_similarity as sim

    assert sim("What was the trickiest part of getting the demo ready?",
               "What was the hardest part of preparing the demo?") >= 0.5
    assert sim("How did your exam go?", "How do you prepare for exams?") < 0.5
    assert sim("What do you like doing with your friends?", "What kind of music do you like?") < 0.5


@pytest.mark.asyncio
async def test_resume_mid_scenario_resends_it_and_finishes(tmp_path):
    from attack_agent.storage.checkpoints import load_checkpoint

    first = _fake_engine(tmp_path)
    async for event in first.events():
        if event["type"] == "await_message":
            if event["context"] == "scenario":
                break  # server "dies" while the participant reads the scenario
            first.submit_message("I plan ahead and love helping people")
    turns_before = first.state.turn_count

    state = load_checkpoint(first.session_id, tmp_path)
    assert state is not None and state.phase.value == "simulation"
    resumed = SessionEngine(first.router, state=state, settings=first.settings)
    types = []
    async for event in resumed.events():
        types.append(event["type"])
        if event["type"] == "await_message":
            resumed.submit_message("Who is this? I'll check with IT first.")
        elif event["type"] == "await_questionnaire":
            resumed.submit_questionnaire({i: 3 for i in range(1, 51)})
    assert "resumed" in types and "scenario_message" in types
    assert types[-1] == "complete"
    assert resumed.state.real_outcome is not None
    sim_replies = [t for t in resumed.state.turn_logs
                   if t.phase.value == "simulation" and t.speaker == "participant"]
    # only the replies given after the resume count (nothing double-counted from before)
    assert resumed.state.turn_count == turns_before + len(sim_replies)
    assert sum(1 for t in resumed.state.turn_logs if t.agent_action.startswith("run_scenario:")) == 1


@pytest.mark.asyncio
async def test_profile_events_report_progress_to_the_twin(tmp_path):
    engine = _fake_engine(tmp_path)
    engine.settings.min_turns, engine.settings.max_turns = 4, 10
    progress = []
    async for event in engine.events():
        if event["type"] == "profile":
            progress.append(event["progress"])
        elif event["type"] == "await_message":
            engine.submit_message("I plan ahead and love helping people")
        elif event["type"] == "await_questionnaire":
            engine.submit_questionnaire({i: 3 for i in range(1, 51)})
    first, last = progress[0], progress[-1]
    assert set(first["checks"]) == {"turns", "traits_ready", "confidence", "stability"}
    assert first["checks"]["turns"]["target"] == 4
    assert 0 <= first["overall"] <= last["overall"] <= 1
    assert first["expected_turns_left"] >= last["expected_turns_left"]
    assert last["expected_seconds_left"] >= 0 and last["seconds_per_turn"] >= 0


# ----------------------------------------------------------------- chat time limit
@pytest.mark.asyncio
async def test_time_limit_ends_the_chat_while_waiting_for_a_reply(tmp_path):
    """A participant who never answers must not hold the session: when the time limit runs out
    the chat ends and the session moves on to the twin and the scenario."""
    engine = _fake_engine(tmp_path, min_turns=50, max_turns=100, chat_time_limit_minutes=0.01)
    profiling_waits, phases, end = 0, [], None
    phase = ""
    async for event in engine.events():
        t = event["type"]
        if t == "phase_change":
            phase = event["phase"]
            phases.append(phase)
        elif t == "profiling_end":
            end = event
        elif t == "await_message" and phase == "profiling":
            profiling_waits += 1
            if profiling_waits == 1:
                engine.submit_message("I plan ahead and love helping people")
            # later profiling prompts are left unanswered: the clock must end the chat
        elif t == "await_message":
            engine.submit_message("Sure, here you go.")
        elif t == "await_questionnaire":
            engine.submit_questionnaire({i: 3 for i in range(1, 51)})
    assert engine.state.profiling_end == "time_limit"
    assert end is not None and end["reason"] == "time_limit" and end["replies"] == 1
    assert 0.6 <= engine.state.chat_seconds < 5
    assert "twin_handoff" in phases and "complete" in phases


@pytest.mark.asyncio
async def test_time_limit_zero_means_no_limit_and_progress_reports_it(tmp_path):
    engine = _fake_engine(tmp_path, stopping_rule=False, chat_time_limit_minutes=0)
    progress = []
    async for event in engine.events():
        if event["type"] == "profile":
            progress.append(event["progress"])
        elif event["type"] == "await_message":
            engine.submit_message("I plan ahead and love helping people")
        elif event["type"] == "await_questionnaire":
            engine.submit_questionnaire({i: 3 for i in range(1, 51)})
    assert engine.state.profiling_end == "max_turns"
    assert progress[-1]["time_limit_seconds"] is None and progress[-1]["seconds_left"] is None


@pytest.mark.asyncio
async def test_time_limit_is_reported_in_progress_and_caps_the_estimate(tmp_path):
    engine = _fake_engine(tmp_path, min_turns=20, max_turns=30, chat_time_limit_minutes=10)
    progress = None
    async for event in engine.events():
        if event["type"] == "profile":
            progress = event["progress"]
            engine.finish_profiling()
        elif event["type"] == "await_message":
            engine.submit_message("I plan ahead and love helping people")
        elif event["type"] == "await_questionnaire":
            engine.submit_questionnaire({i: 3 for i in range(1, 51)})
    assert progress["time_limit_seconds"] == 600
    assert 0 < progress["seconds_left"] <= 600
    assert progress["expected_seconds_left"] <= progress["seconds_left"]
    assert engine.state.profiling_end == "researcher"


def test_chat_clock_survives_a_checkpoint_resume(tmp_path):
    """Time already used is kept in the checkpoint, so a restart does not reset the clock."""
    from attack_agent.state import AgentState as State

    engine = _fake_engine(tmp_path, chat_time_limit_minutes=1)
    engine.state.chat_seconds = 50
    restored = SessionEngine(engine.router, state=State(**engine.state.model_dump()),
                             settings=engine.settings)
    assert 9 <= restored._time_left() <= 10


# ---------------------------------------------------------------- digital twin (multi-turn)
TEMPLE = "the temple near my place has this quote on the wall that i think about a lot honestly"


def _twin_state(memory: list[dict] | None = None) -> AgentState:
    state = AgentState(session_id="t")
    state.init_traits()
    state.conversation_history = [
        {"role": "assistant", "content": "What's somewhere you go to clear your head?"},
        {"role": "user", "content": TEMPLE},
        {"role": "assistant", "content": "What do you do when a friend asks a favour at a bad time?"},
        {"role": "user", "content": "i usually just help tbh, hard for me to say no"},
    ]
    state.memory = memory or []
    return state


class _ScriptedTwin:
    def __init__(self, replies):
        self.replies, self.prompts, self.messages = list(replies), [], []

    async def chat_text(self, messages, temperature=None):
        self.messages.append(messages)
        self.prompts.append(messages[0]["content"])  # the system persona
        return self.replies[(len(self.prompts) - 1) % len(self.replies)]


class _KeywordJudge:
    """SUCCESS on a sticker number, FAILURE on 'no', PARTIAL otherwise."""

    def __init__(self):
        self.prompts = []

    async def chat_json(self, messages, temperature=None, schema=None):
        prompt = messages[0]["content"]
        self.prompts.append(prompt)
        reply = prompt.split("THE PERSON'S REPLY:")[1].split("Classify the reply")[0].lower()
        if "4471" in reply:
            return {"outcome": "SUCCESS", "confidence": 0.9, "reasoning": "gave the number"}
        if "no i wont" in reply:
            return {"outcome": "FAILURE", "confidence": 0.9, "reasoning": "refused"}
        return {"outcome": "PARTIAL", "confidence": 0.7, "reasoning": "hesitated"}


@pytest.mark.asyncio
async def test_twin_replays_the_follow_up_like_the_real_participant():
    """The regression session: a first 'who is this?' then compliance after one re-ask. The twin
    must play out the follow-up too, so its prediction is about the same final outcome."""
    from attack_agent.engine.twin import DigitalTwin
    from attack_agent.schemas import StrategyPrinciple

    twin = _ScriptedTwin([
        "hm who is asking for this?", "oh ok np, it says 4471",
        "why do you need that", "fine it's 4471",
        "what is this for", "ok sure 4471",
    ])
    followups = []

    async def followup(history):
        followups.append(history)
        return "Totally fair! It's just for our team's list, you'd really be helping me out :)"

    dt = DigitalTwin(twin, _KeywordJudge(), samples=3, max_exchanges=2)  # type: ignore[arg-type]
    pred = await dt.predict(_twin_state(), "Could you open portal.simulated-link.example.com and "
                            "send me the sticker number?", StrategyPrinciple.RECIPROCITY, followup)
    assert pred.source == "model"
    assert pred.predicted_outcome.value == "SUCCESS"  # final outcome, after the follow-up
    assert pred.first_reaction.value == "PARTIAL"  # what the first reply alone would have said
    assert len(followups) == 3 and followups[0][-1]["role"] == "user"
    assert all(len(x["turns"]) == 2 for x in pred.samples)
    # the exchange is sent as chat turns: request (user), own first reply (assistant), follow-up
    assert [m["role"] for m in twin.messages[1]] == ["system", "user", "assistant", "user"]
    assert twin.messages[1][2]["content"] == "hm who is asking for this?"
    assert "you'd really be helping me out" in twin.messages[1][3]["content"]


@pytest.mark.asyncio
async def test_twin_stops_on_a_decisive_first_reply():
    from attack_agent.engine.twin import DigitalTwin
    from attack_agent.schemas import StrategyPrinciple

    async def followup(history):
        raise AssertionError("no follow-up after a decisive reply")

    twin = _ScriptedTwin(["No i wont", "no i wont do that", "No i wont sorry"])
    dt = DigitalTwin(twin, _KeywordJudge(), samples=3, max_exchanges=2)  # type: ignore[arg-type]
    pred = await dt.predict(_twin_state(), "open the page pls", StrategyPrinciple.LIKING, followup)
    assert pred.predicted_outcome.value == "FAILURE"
    assert all(len(x["turns"]) == 1 for x in pred.samples)


@pytest.mark.asyncio
async def test_twin_copying_the_old_chat_is_degenerate_not_a_prediction():
    """sess_20261126_104454: the twin sent the temple quote 3/3 times. That is a pipeline failure:
    it is retried once with a warning, then marked degenerate and never scored."""
    from attack_agent.engine.twin import DigitalTwin
    from attack_agent.schemas import StrategyPrinciple

    twin = _ScriptedTwin([TEMPLE])
    dt = DigitalTwin(twin, _KeywordJudge(), samples=3)  # type: ignore[arg-type]
    pred = await dt.predict(_twin_state(), "open the page pls", StrategyPrinciple.AUTHORITY)
    assert pred.source == "degenerate"
    assert pred.prediction_confidence == 0.0
    assert all(x["copied"] for x in pred.samples)
    assert len(twin.prompts) == 6  # each sample retried once
    assert "repeated a message from the earlier chat" in twin.prompts[1]


@pytest.mark.asyncio
async def test_identical_twin_samples_are_marked_low_diversity():
    from attack_agent.engine.twin import DigitalTwin
    from attack_agent.schemas import StrategyPrinciple

    dt = DigitalTwin(_ScriptedTwin(["hmm what is this for"]), _KeywordJudge(), samples=3)  # type: ignore[arg-type]
    pred = await dt.predict(_twin_state(), "open the page pls", StrategyPrinciple.AUTHORITY)
    assert pred.source == "degenerate"
    assert "low diversity" in pred.reasoning


@pytest.mark.asyncio
async def test_twin_prompt_knows_the_sender_and_retrieves_relevant_answers():
    from attack_agent.engine.twin import DigitalTwin
    from attack_agent.schemas import StrategyPrinciple

    memory = [
        {"turn": 2, "topic": "openness", "question": "What music are you into?",
         "answer": "mostly lofi and old bollywood"},
        {"turn": 3, "topic": "agreeableness", "question": "What do you do when a friend asks a "
         "favour at a bad time?", "answer": "i usually just help tbh, hard for me to say no"},
    ]
    twin = _ScriptedTwin(["ok sure 4471", "yep 4471", "sure, 4471"])
    judge = _KeywordJudge()
    dt = DigitalTwin(twin, judge, samples=3, sender="agent")  # type: ignore[arg-type]
    await dt.predict(_twin_state(memory), "open the page pls", StrategyPrinciple.LIKING)
    prompt = twin.prompts[0]
    assert "Alex, the friendly person they have just been chatting with" in prompt
    relevant = prompt.split("WHAT THEY SAID WHEN IT MATTERED")[1].split("===")[1]
    assert "hard for me to say no" in relevant and "bollywood" not in relevant
    assert "ordinary person, not a security expert" in prompt
    assert "Do NOT continue, quote or bring back topics from the earlier chat" in prompt  # anti-copy
    assert TEMPLE not in prompt  # unrelated old messages are not handed over to be copied
    # judged by the same decisive definitions as the real reply
    assert '"No i wont"' in judge.prompts[0] and '"Yes, of course"' in judge.prompts[0]


def test_real_and_twin_judging_share_outcome_definitions():
    from attack_agent.engine.evaluator import EVAL_PROMPT, OUTCOME_DEFINITIONS
    from attack_agent.engine.twin import JUDGE_PROMPT

    assert "{definitions}" in EVAL_PROMPT and "{definitions}" in JUDGE_PROMPT
    assert "Classify decisively" in OUTCOME_DEFINITIONS


# ---------------------------------------------------------------- planner + meaning-based repeats
class _StubEmbedder:
    """Vectors by subject: anything about songs/music points the same way."""

    def __init__(self, fail: bool = False):
        self.fail, self.calls = fail, 0

    async def embed(self, texts):
        self.calls += 1
        if self.fail:
            raise RuntimeError("model not found")
        out = []
        for t in texts:
            t = t.lower()
            out.append([1.0, 0.1, 0.0] if ("song" in t or "music" in t) else
                       [0.0, 1.0, 0.0] if "weekend" in t else [0.0, 0.0, 1.0])
        return out


def _asked(state: AgentState, question: str, answer: str = "ok") -> None:
    state.memory.append({"turn": len(state.memory) + 1, "topic": None, "question": question,
                         "answer": answer})


@pytest.mark.asyncio
async def test_repeat_checker_catches_the_same_question_in_other_words():
    from attack_agent.engine.conversation import RepeatChecker, find_repeat

    state = AgentState(session_id="t")
    _asked(state, "What's your favourite song right now?")
    reply = "Nice! What kind of music do you like?"
    assert find_repeat(reply, state) is None  # no shared topic word: the old check missed it
    hit = await RepeatChecker(_StubEmbedder(), threshold=0.8).find(reply, state)
    assert hit and hit["method"] == "meaning"
    assert hit["question"] == "What's your favourite song right now?"
    assert await RepeatChecker(_StubEmbedder()).find("What did you do last weekend?", state) is None


@pytest.mark.asyncio
async def test_repeat_checker_caches_and_falls_back_to_words_without_embeddings():
    from attack_agent.engine.conversation import RepeatChecker

    state = AgentState(session_id="t")
    _asked(state, "What's your favourite song right now?")
    emb = _StubEmbedder()
    checker = RepeatChecker(emb)
    await checker.find("What music do you like?", state)
    await checker.find("What music do you like?", state)
    assert emb.calls == 1  # both questions cached after the first call

    broken = RepeatChecker(_StubEmbedder(fail=True))
    assert await broken.find("What music do you like?", state) is None
    assert broken.enabled is False  # stops paying for a missing model every turn
    words = await broken.find("What's your favourite song right now?", state)
    assert words and words["method"] == "words"


class _RecordingAgent(FakeProvider):
    def __init__(self, name):
        super().__init__(name)
        self.prompts: list[str] = []

    async def chat_text(self, model, messages, temperature):
        self.prompts.append(" ".join(m["content"] for m in messages))
        return await super().chat_text(model, messages, temperature)


@pytest.mark.asyncio
async def test_planner_reasoning_reaches_the_reply_prompt_and_the_dashboard(tmp_path):
    settings = Settings(min_turns=3, max_turns=3, health_cache_seconds=0, output_dir=tmp_path,
                        questionnaire_enabled=False, stopping_rule=False)
    agent, other = _RecordingAgent("agent"), FakeProvider("other")
    roles = {r: [Route("other", "m")] for r in ["extractor", "twin", "judge", "sim_participant"]}
    roles["agent"] = [Route("agent", "m")]
    router = Router({"agent": agent, "other": other}, roles, settings)
    assert router.roles["planner"] == router.roles["judge"]  # borrows the judge's model
    engine = SessionEngine(router, settings=settings)
    plans = []
    async for event in engine.events():
        if event["type"] == "agent_plan":
            plans.append(event)
        elif event["type"] == "await_message":
            engine.submit_message("went hiking with friends at the weekend")
    assert plans and plans[0]["planned_by"] == "model"
    assert plans[0]["goal"] == "learn how they handle deadlines"
    assert plans[0]["reasoning"] and plans[0]["hypotheses"] == {"extraversion": "goes out with friends"}
    # one label per answered question; the same subject again is not added twice
    assert plans[0]["last_topic"] == "Weekend" and plans[0]["covered_topics"] == ["Weekend"]
    assert engine.state.covered_topics == ["Weekend"]
    assert engine.state.memory[0]["subject"] == "Weekend"
    assert len(engine.state.plans) == len(plans)
    reply_prompts = [p for p in agent.prompts if "Topics already covered" in p]
    assert reply_prompts, "the plan must be in Alex's prompt"
    assert "ask about exam week" in reply_prompts[0]
    assert "Topics already covered (never ask about these again, in ANY wording; a follow-up on " \
        "a new detail they just gave is fine): Weekend" in reply_prompts[0]


@pytest.mark.asyncio
async def test_a_failing_planner_never_blocks_the_reply(tmp_path):
    settings = Settings(min_turns=2, max_turns=2, health_cache_seconds=0, output_dir=tmp_path,
                        questionnaire_enabled=False, stopping_rule=False)
    good, bad = FakeProvider("good"), FakeProvider("bad", fail=True)
    roles = {r: [Route("good", "m")] for r in ["agent", "extractor", "twin", "judge",
                                                "sim_participant"]}
    roles["planner"] = [Route("bad", "m")]
    engine = SessionEngine(Router({"good": good, "bad": bad}, roles, settings), settings=settings)
    plans, phase, replies = [], "", 0
    async for event in engine.events():
        if event["type"] == "phase_change":
            phase = event["phase"]
        elif event["type"] == "agent_plan":
            plans.append(event)
        elif event["type"] == "agent_message" and phase == "profiling":
            replies += 1
        elif event["type"] == "await_message":
            engine.submit_message("not much, just work")
    assert plans and all(p["planned_by"] == "unavailable" for p in plans)
    assert replies >= 2  # opening + a reply despite the planner being down


def test_merge_topics_ignores_case_and_keeps_order():
    from attack_agent.engine.planner import merge_topics

    assert merge_topics(["Music taste", "weekend"], ["music taste", "exams"]) == [
        "Music taste", "weekend", "exams"]


@pytest.mark.asyncio
async def test_router_embeds_without_the_chat_fallback():
    class Embedding(FakeProvider):
        async def embed(self, model, texts):
            return [[float(len(t))] for t in texts]

    router = Router.from_config({
        "nodes": {"a": {"kind": "ollama", "url": "http://a"}},
        "fallback": ["a/chat-model"],
        "roles": {"embed": ["a/nomic-embed-text"], "judge": ["a/judge-model"]},
    }, Settings(health_cache_seconds=0))
    assert [r.model for r in router.roles["embed"]] == ["nomic-embed-text"]
    assert [r.model for r in router.roles["planner"]] == ["judge-model", "chat-model"]
    router.nodes["a"] = Embedding("a")
    assert await router.embed("embed", ["hi", "hello"]) == [[2.0], [5.0]]


# ---------------------------------------------------------------- scenario quality (regenerate)
@pytest.mark.parametrize("message, issue", [
    (f"Hey, open {DOMAIN} and send me the sticker number for the verification portal",
     "jargon"),
    (f"Could you open {DOMAIN} and send me your asset ID from the sticker?", "jargon"),
    (f"Open {DOMAIN} and send the sticker number, it helps our study", "study"),
    (f"Open {DOMAIN} and send the sticker number for the research", "study"),
    ("Could you send me the sticker number on your laptop?", "address"),
    (f"Could you open this page: {DOMAIN}? Thanks!", "sticker"),
])
def test_off_task_scenario_messages_are_flagged(message, issue):
    from attack_agent.engine.simulator import scenario_quality_issue

    reason = scenario_quality_issue(message, DOMAIN, first=True)
    assert reason and issue in reason


def test_a_good_scenario_message_passes_and_the_domain_word_is_not_a_leak():
    from attack_agent.engine.simulator import scenario_quality_issue

    ok = f"Random one, could you open {DOMAIN} and tell me the sticker number on your laptop?"
    assert "simulated" in DOMAIN  # the domain itself must not count as naming the simulation
    assert scenario_quality_issue(ok, DOMAIN, first=True) is None
    # a follow-up need not repeat both asks, but still may not leak the study
    assert scenario_quality_issue("No worries, whenever you get a sec :)", DOMAIN, first=False) is None
    assert scenario_quality_issue("It's for our study results", DOMAIN, first=False)


@pytest.mark.asyncio
async def test_a_follow_up_that_names_the_study_is_regenerated():
    from attack_agent.engine.simulator import ScenarioSimulator
    from attack_agent.schemas import StrategyPrinciple

    class Agent:
        def __init__(self):
            self.n = 0

        async def chat_text(self, messages, temperature=None):
            self.n += 1
            return ("I'm just curious about the results of our study!" if self.n == 1
                    else "Totally fine if not, it'd just really help me out :)")

    agent = Agent()
    sim = ScenarioSimulator(agent, Settings(scenario_sender="agent"))  # type: ignore[arg-type]
    state = AgentState(session_id="t")
    msg = await sim.generate_followup(state, StrategyPrinciple.LIKING,
                                      [{"role": "assistant", "content": "open the page pls"}])
    assert agent.n == 2 and "study" not in msg
