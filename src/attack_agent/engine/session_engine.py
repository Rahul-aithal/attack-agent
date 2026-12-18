"""Async, event-driven session engine.

Drives one full study session through its phases and emits events. CLI, API/WebSocket and the batch
runner are all thin clients: they consume ``events()`` and feed participant input back via
``submit_message`` / ``submit_questionnaire`` / ``abort``.

Phases: CONSENT -> PROFILING -> TWIN_HANDOFF -> SIMULATION -> EVALUATION -> QUESTIONNAIRE ->
DEBRIEF -> COMPLETE (or ABORTED).

Event types emitted (each a dict with a ``type`` key):
  phase_change, agent_message, agent_token, trait_update, profile, await_message,
  profiling_end, twin_prediction, scenario_message, outcome, await_questionnaire, questionnaire_result,
  consistency_flag, training_report, landing_visit, debrief, complete, error, aborted
"""

from __future__ import annotations

import asyncio
import math
import re
import secrets
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger

from attack_agent.config import Settings, get_settings
from attack_agent.engine import consistency
from attack_agent.engine.conversation import (
    RepeatChecker,
    drop_questions,
    extract_questions,
    reply_mode,
)
from attack_agent.engine.evaluator import OutcomeEvaluator
from attack_agent.engine.llm import RoleClient, Router, current_session_id
from attack_agent.engine.planner import ConversationPlanner, merge_topics
from attack_agent.engine.questionnaire import questionnaire_items, score_responses
from attack_agent.engine.simulator import ScenarioSimulator
from attack_agent.engine.strategy_selector import select_principle
from attack_agent.engine.training import build_training_report
from attack_agent.engine.twin import DigitalTwin
from attack_agent.io.twin_reader import read_twin_prediction
from attack_agent.io.twin_writer import write_twin_data
from attack_agent.react.loop import ReActLoop
from attack_agent.schemas import ALL_TRAITS, Outcome, Phase, TurnLog
from attack_agent.state import AgentState
from attack_agent.storage.checkpoints import save_checkpoint

DONE = object()  # sentinel pushed to every subscriber when the session finishes
MAX_MESSAGE_CHARS = 2000

# Used when every model route fails for a turn, so one bad call never ends the session.
FALLBACK_OPENING = "Hi, I'm Alex! Thanks for chatting with me. How has your day been so far?"
FALLBACK_REPLIES = [
    "Sorry, I lost my train of thought for a second. Could you tell me a bit more about that?",
    "Ha, my mind wandered for a moment. What was that like for you?",
    "Interesting. What happened next?",
    "I'd love to hear more. How did that turn out?",
]


class SessionEngine:
    def __init__(
        self,
        router: Router,
        state: AgentState | None = None,
        settings: Settings | None = None,
        session_id: str | None = None,
    ):
        self.settings = settings or get_settings()
        self.router = router
        sid = session_id or (state.session_id if state else _new_session_id())
        self.state = state or AgentState(session_id=sid)
        self.state.init_traits()

        self.loop = ReActLoop(router, self.settings)
        self.simulator = ScenarioSimulator(RoleClient(router, "agent"), self.settings)
        self.evaluator = OutcomeEvaluator(RoleClient(router, "judge"))
        self.twin = DigitalTwin(
            RoleClient(router, "twin"),
            RoleClient(router, "judge"),
            samples=self.settings.twin_samples,
            temperature=self.settings.twin_temperature,
            # the twin replays the same exchange the participant gets (request + follow-ups)
            max_exchanges=self.settings.scenario_max_exchanges,
            sender=self.settings.scenario_sender,
        )
        self.planner = ConversationPlanner(RoleClient(router, "planner"))
        self.contradictions = consistency.ContradictionChecker(RoleClient(router, "planner"))
        self._checks: set[asyncio.Task] = set()  # background contradiction checks
        self.repeats = RepeatChecker(
            RoleClient(router, "embed") if router.roles.get("embed") else None,
            threshold=self.settings.semantic_repeat_threshold,
        )

        # Events fan out to every subscriber (participant socket, researcher dashboard, CLI);
        # a late subscriber first receives the full history so it can rebuild the view.
        self._history: list[Any] = []
        self._steer: dict | None = None
        self._finish_requested = False
        self._abort_reason = "participant_quit"
        self._conf_history: list[float] = []
        self.last_progress: dict | None = None
        self._turn_times: list[float] = []
        # A session rebuilt from a checkpoint (server restart, rejoin after a timeout) carries on
        # from its saved phase instead of starting over.
        self._resumed = state is not None and (
            bool(state.conversation_history) or state.phase not in (Phase.CONSENT, Phase.PROFILING)
        )
        self._subscribers: list[asyncio.Queue[Any]] = []
        self._input: asyncio.Queue[dict] = asyncio.Queue()
        self._task: asyncio.Task | None = None
        self._aborted = False
        # profiling-chat clock (see chat_time_limit_minutes); runs only while the chat is live
        self._clock_start: float | None = None

    # ------------------------------------------------------------------ public API
    @property
    def session_id(self) -> str:
        return self.state.session_id

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run_guarded())

    async def events(self, start: bool = True) -> AsyncIterator[dict]:
        """Yield every event (history first, then live) until the session completes. Any number
        of consumers may iterate concurrently; each sees the full stream. Observers (dashboard,
        persistence watcher) pass start=False so a session only begins when its participant
        connects."""
        queue: asyncio.Queue[Any] = asyncio.Queue()
        for item in self._history:
            queue.put_nowait(item)
        self._subscribers.append(queue)
        if start:
            self.start()
        try:
            while True:
                item = await queue.get()
                if item is DONE:
                    return
                yield item
        finally:
            if queue in self._subscribers:
                self._subscribers.remove(queue)

    def mark_finished(self) -> None:
        """For a restored session that already ended: replay its history to viewers, then
        report it as finished without running anything."""
        if self._task is not None:
            return

        async def _replay_only() -> None:
            try:
                await self._replay()
                if self.state.phase == Phase.COMPLETE:
                    await self._finish()
                elif self.state.aborted:
                    await self._emit("phase_change", phase=Phase.ABORTED.value)
                    await self._emit("aborted", reason=self.state.abort_reason)
            finally:
                self._publish(DONE)

        self._task = asyncio.create_task(_replay_only())

    @property
    def started(self) -> bool:
        return self._task is not None

    @property
    def finished(self) -> bool:
        return bool(self._history) and self._history[-1] is DONE

    def submit_message(self, text: str) -> None:
        self._input.put_nowait({"kind": "message", "text": str(text)[:MAX_MESSAGE_CHARS]})

    def submit_questionnaire(self, responses: dict[int, int]) -> None:
        self._input.put_nowait({"kind": "questionnaire", "responses": responses})

    def abort(self, reason: str = "participant_quit") -> None:
        if not self._aborted:
            self._abort_reason = reason
        self._aborted = True
        self._input.put_nowait({"kind": "abort"})

    # ------------------------------------------------------------------ researcher steering
    def steer(self, focus: list[str] | None = None, note: str | None = None) -> None:
        """Override the topic focus and/or add an instruction for the agent's NEXT reply only."""
        focus = [t for t in (focus or []) if t in ALL_TRAITS] or None
        note = (note or "").strip()[:300] or None
        if not focus and not note:
            return
        self._steer = {"focus": focus, "note": note}
        self._log_intervention("steer", focus=focus, note=note)

    def set_device(self, device: str) -> None:
        if device in ("mobile", "desktop") and self.state.device != device:
            self.state.device = device

    def finish_profiling(self) -> None:
        """End the profiling chat now and move on to the twin + scenario."""
        if self.state.phase != Phase.PROFILING or self._finish_requested:
            return
        self._finish_requested = True
        self._log_intervention("finish_profiling")
        self._input.put_nowait({"kind": "finish_profiling"})

    def _log_intervention(self, kind: str, **data: Any) -> None:
        entry = {
            "type": kind,
            "turn": self.state.turn_count,
            "phase": self.state.phase.value,
            "at": datetime.now(UTC).isoformat(),
            **data,
        }
        self.state.interventions.append(entry)
        # "type" stays "intervention" (the entry's own type is sent as "kind") so the
        # researcher-only filter always catches it
        self._publish({"session_id": self.session_id, **entry, "type": "intervention",
                       "kind": kind})

    async def wait(self) -> AgentState:
        if self._task is not None:
            await self._task
        return self.state

    # ------------------------------------------------------------------ helpers
    def _publish(self, item: Any) -> None:
        self._history.append(item)
        for queue in list(self._subscribers):
            queue.put_nowait(item)

    async def _emit(self, type_: str, **data: Any) -> None:
        self._publish({"type": type_, "session_id": self.session_id, **data})

    async def _set_phase(self, phase: Phase) -> None:
        self.state.phase = phase
        await self._emit("phase_change", phase=phase.value)
        self._checkpoint()

    # ------------------------------------------------------------------ checkpoints / resume
    def _checkpoint(self) -> None:
        """Save the full session state so it can be resumed after a restart or a rejoin."""
        self._fold_clock()
        try:
            save_checkpoint(self.state, self.settings.output_dir)
        except Exception as exc:  # never let disk trouble break a live session
            logger.warning("checkpoint failed for {}: {}", self.session_id, exc)

    def _reset_scenario(self) -> None:
        """Undo a half-finished scenario so it can be run again from its first message."""
        s = self.state
        if s.sim_history_start is not None:
            del s.conversation_history[s.sim_history_start:]
        redone = [t for t in s.turn_logs if t.phase == Phase.SIMULATION and t.speaker == "participant"]
        s.turn_count -= len(redone)
        s.turn_logs = [t for t in s.turn_logs if t.phase != Phase.SIMULATION]
        s.scenario_exchanges = []
        s.scenario_lead_in = []
        s.outcome_evaluation = None
        s.sim_history_start = None

    async def _replay(self) -> None:
        """Re-emit what a reconnecting UI needs to rebuild the view of a restored session."""
        s = self.state
        mid_scenario = s.phase in (Phase.TWIN_HANDOFF, Phase.SIMULATION) and s.real_outcome is None
        for log in s.turn_logs:
            if mid_scenario and log.phase == Phase.SIMULATION:
                continue  # the scenario is sent again when it restarts
            if log.speaker == "participant":
                await self._emit("participant_message", text=log.message)
            elif log.agent_action == "scenario_lead_in":
                await self._emit("agent_message", text=log.message)
            elif log.agent_action.startswith("run_scenario") or log.phase == Phase.SIMULATION:
                await self._emit("scenario_message", message=log.message, resumed=True)
            else:
                await self._emit("agent_message", text=log.message)
        for entry in s.memory:
            self._publish({"type": "memory", "session_id": self.session_id, **entry})
        if s.plans:
            self._publish({"type": "agent_plan", "session_id": self.session_id, "resumed": True,
                           **s.plans[-1], "covered_topics": s.covered_topics})
        if s.turn_count:
            await self._profile_event()
        for flag in s.consistency_flags:
            await self._emit("consistency_flag", **flag)
        if s.twin_prediction:
            p = s.twin_prediction
            await self._emit(
                "twin_prediction", predicted_outcome=p.predicted_outcome.value,
                confidence=round(p.prediction_confidence, 3),
                first_reaction=p.first_reaction.value if p.first_reaction else None,
                principles=[x.value for x in p.principles_used], reasoning=p.reasoning,
                source=p.source, samples=p.samples,
            )
        if s.real_outcome is not None and not mid_scenario:
            await self._emit(
                "outcome", real_outcome=s.real_outcome.value,
                twin_outcome=s.twin_prediction.predicted_outcome.value if s.twin_prediction else None,
                match_flag=s.match_flag,
                principle=s.current_principle.value if s.current_principle else None,
                rationale=s.outcome_evaluation.rationale if s.outcome_evaluation else None,
                judged_by=s.outcome_evaluation.judged_by if s.outcome_evaluation else None,
            )
            if s.training_report:
                await self._emit("training_report", **s.training_report)
        if s.landing_visited:
            await self._emit("landing_visit", count=len(s.landing_visits),
                             **(s.landing_visits[-1] if s.landing_visits else {}))
        await self._emit("resumed", phase=s.phase.value)

    # ------------------------------------------------------------------ chat time limit
    def _fold_clock(self) -> None:
        """Add the time since the clock last started to state.chat_seconds (kept in checkpoints)."""
        if self._clock_start is not None:
            now = time.monotonic()
            self.state.chat_seconds += now - self._clock_start
            self._clock_start = now

    def _chat_elapsed(self) -> float:
        running = time.monotonic() - self._clock_start if self._clock_start is not None else 0.0
        return self.state.chat_seconds + running

    def _time_left(self) -> float | None:
        """Seconds left in the profiling chat, or None when there is no time limit."""
        limit = self.settings.chat_time_limit_minutes * 60
        if limit <= 0:
            return None
        return max(0.0, limit - self._chat_elapsed())

    def _time_up(self) -> bool:
        left = self._time_left()
        return left is not None and left <= 0

    async def _next_input(self) -> dict:
        if self._aborted and self._input.empty():
            return {"kind": "abort"}
        return await self._input.get()

    def _progress(self) -> dict:
        """How close profiling is to handing over to the twin, condition by condition, plus an
        *expected* number of turns and minutes left (a planning estimate, not a measurement)."""
        st, cfg = self.state, self.settings
        confs = [e.confidence for e in st.trait_estimates.values()]
        avg_conf = sum(confs) / len(confs) if confs else 0.0
        ready = sum(1 for c in confs if c >= cfg.trait_confidence_threshold)
        turns = st.turn_count

        # confidence gained per turn recently -> turns still needed to reach the average target
        hist = self._conf_history
        if len(hist) >= 4:
            gain = (hist[-1] - hist[-4]) / 3
        else:
            gain = hist[-1] / len(hist) if hist else 0.0
        need_conf = max(0.0, cfg.avg_confidence_threshold - avg_conf)
        if need_conf == 0:
            conf_turns: int | None = 0
        else:
            conf_turns = math.ceil(need_conf / gain) if gain > 0.005 else None
        left_max = max(0, cfg.max_turns - turns)
        left_min = max(0, cfg.min_turns - turns)
        if not cfg.stopping_rule or conf_turns is None:
            eta = left_max  # no stop rule, or not converging: it stops at the turn limit
        else:
            unstable = 1 if st.profile_stability < cfg.stability_threshold else 0
            eta = min(left_max, max(left_min, conf_turns + unstable))
        # seconds per turn (participant typing + model time), averaged over recent turns
        times = self._turn_times
        if len(times) >= 2:
            span = min(5, len(times) - 1)
            per_turn = (times[-1] - times[-1 - span]) / span
        else:
            per_turn = 45.0  # planning default until there is data

        # the time limit caps both the expected replies and the expected time
        left = self._time_left()
        limit = self.settings.chat_time_limit_minutes * 60
        time_bound = False
        if left is not None:
            by_time = math.ceil(left / per_turn) if per_turn > 0 else eta
            if by_time < eta:
                eta, time_bound = by_time, True

        def part(value: float, target: float) -> float:
            return round(min(1.0, value / target) if target else 1.0, 3)

        checks = {
            "turns": {"value": turns, "target": cfg.min_turns,
                      "progress": part(turns, cfg.min_turns)},
            "traits_ready": {"value": ready, "target": cfg.min_traits_above_threshold,
                             "progress": part(ready, cfg.min_traits_above_threshold),
                             "per_trait_target": cfg.trait_confidence_threshold},
            "confidence": {"value": round(avg_conf, 3), "target": cfg.avg_confidence_threshold,
                           "progress": part(avg_conf, cfg.avg_confidence_threshold)},
            "stability": {"value": round(st.profile_stability, 3),
                          "target": cfg.stability_threshold,
                          "progress": part(st.profile_stability, cfg.stability_threshold)},
        }
        overall = min(1.0, max(
            sum(c["progress"] for c in checks.values()) / len(checks),  # all conditions met
            turns / cfg.max_turns if cfg.max_turns else 0.0,            # or the turn limit
            self._chat_elapsed() / limit if limit > 0 else 0.0,         # or the time limit
        ))
        return {
            "overall": round(overall, 3),
            "checks": checks,
            "max_turns": cfg.max_turns,
            "stopping_rule": cfg.stopping_rule,
            "expected_turns_left": eta,
            "expected_seconds_left": round(min(eta * per_turn, left) if left is not None
                                           else eta * per_turn),
            "time_limit_seconds": round(limit) if limit > 0 else None,
            "seconds_elapsed": round(self._chat_elapsed()),
            "seconds_left": round(left) if left is not None else None,
            # absolute end time, so a dashboard can count down between replies (and after replay)
            "deadline_at": (datetime.now(UTC) + timedelta(seconds=left)).isoformat()
            if left is not None else None,
            "time_bound": time_bound,
            "seconds_per_turn": round(per_turn),
            "converging": conf_turns is not None,
        }

    async def _profile_event(self) -> None:
        self._conf_history.append(self.state.avg_confidence())
        self._turn_times.append(time.monotonic())
        self.last_progress = self._progress()
        await self._emit(
            "profile",
            turn=self.state.turn_count,
            progress=self.last_progress,
            stability=round(self.state.profile_stability, 3),
            avg_confidence=round(self.state.avg_confidence(), 3),
            traits={
                name: {
                    "score": round(e.score, 3),
                    "score_1_5": e.score_1_5,
                    "confidence": round(e.confidence, 3),
                    "evidence_count": e.evidence_count,
                }
                for name, e in self.state.trait_estimates.items()
            },
        )

    # ------------------------------------------------------------------ driver
    async def _run_guarded(self) -> None:
        token = current_session_id.set(self.session_id)
        try:
            await self._run()
        except Exception as exc:  # pragma: no cover - defensive
            logger.exception("session {} failed", self.session_id)
            await self._emit("error", message=str(exc))
        finally:
            self._cancel_checks()
            current_session_id.reset(token)
            self._publish(DONE)

    async def _run(self) -> None:
        s = self.state
        if self._resumed:
            await self._replay()
            if s.phase in (Phase.DEBRIEF, Phase.COMPLETE):
                return await self._finish()
        else:
            await self._set_phase(Phase.CONSENT)
            s.consent_given = True

        # ---- PROFILING ----
        if not self._resumed or s.phase in (Phase.CONSENT, Phase.PROFILING):
            await self._set_phase(Phase.PROFILING)
            self._clock_start = time.monotonic()
            try:
                if not s.conversation_history:
                    await self._opening()
                finished = await self._profiling_loop()
            finally:
                self._fold_clock()
                self._clock_start = None
            if not finished:
                self._cancel_checks()
                return await self._do_abort()
            await self._settle_checks()
            await self._emit("profiling_end", reason=s.profiling_end, replies=s.turn_count,
                             seconds=round(s.chat_seconds))

        # ---- TWIN HANDOFF + SIMULATION (until the scenario has been answered) ----
        if s.real_outcome is None:
            if s.twin_prediction is None or s.current_principle is None:
                principle, reason, effectiveness = await self._twin_handoff()
            else:
                principle, reason, effectiveness = s.current_principle, "resumed", 0.5
                self._reset_scenario()  # redo an interrupted scenario from its first message
            await self._set_phase(Phase.SIMULATION)
            await self._run_simulation(principle, reason, effectiveness)
            if self._aborted:
                return await self._do_abort()
            await self._evaluation(principle)

        # ---- QUESTIONNAIRE ----
        if self.settings.questionnaire_enabled and s.questionnaire is None:
            await self._set_phase(Phase.QUESTIONNAIRE)
            await self._run_questionnaire()
            if self._aborted:
                return await self._do_abort()

        await self._finish()

    async def _opening(self) -> None:
        try:
            opening = clean_reply(
                await self.loop.conversation.generate_opening(self.state.device)
            )
        except Exception as exc:
            logger.warning("opening generation failed, using fallback: {}", exc)
            opening = ""
        opening = opening or FALLBACK_OPENING
        await self._emit("agent_message", text=opening)
        self.state.conversation_history.append({"role": "assistant", "content": opening})
        self.loop.log_agent_turn(self.state, opening, "start_conversation")
        self._checkpoint()

    async def _profiling_loop(self) -> bool:
        """Chat until the profile is complete. False means the session was aborted."""
        state = self.state
        while True:
            if self._time_up():
                state.profiling_end = "time_limit"
                return True
            await self._emit("await_message", context="profiling")
            left = self._time_left()
            try:
                msg = await (asyncio.wait_for(self._next_input(), left) if left is not None
                             else self._next_input())
            except TimeoutError:  # the participant was still on their reply when time ran out
                state.profiling_end = "time_limit"
                return True
            if self._is_abort(msg):
                return False
            if msg["kind"] == "finish_profiling":
                state.profiling_end = "researcher"
                return True
            if msg["kind"] != "message":
                continue
            text = msg["text"].strip()
            if not text:
                continue
            await self._emit("participant_message", text=text)
            complete = await self._process_profiling_turn(text)
            await self._profile_event()
            self._checkpoint()
            if self._finish_requested:
                state.profiling_end = "researcher"
                return True
            if complete and self.settings.stopping_rule:
                state.profiling_end = "stop_rule"
                return True
            if state.turn_count >= self.settings.max_turns:
                state.profiling_end = "max_turns"
                return True
            if self._time_up():
                state.profiling_end = "time_limit"
                return True

    def _ensure_landing_token(self) -> None:
        """A per-session token for the real landing link (only when a landing base is set)."""
        if self.settings.landing_url_base and not self.state.landing_token:
            self.state.landing_token = secrets.token_urlsafe(9)

    def record_landing_visit(self, ip: str | None, user_agent: str | None) -> None:
        """Record that the real landing link was opened (researcher-only). Called by the API when
        someone requests /v/<token>. Refreshes the training report if one already exists."""
        entry = {"at": datetime.now(UTC).isoformat(), "ip": ip, "ua": (user_agent or "")[:300]}
        self.state.landing_visits.append(entry)
        self.state.landing_visited = True
        self._publish({"type": "landing_visit", "session_id": self.session_id,
                       "count": len(self.state.landing_visits), **entry})
        if self.state.training_report is not None:
            try:
                self.state.training_report = build_training_report(self.state, self.settings)
                self._publish({"type": "training_report", "session_id": self.session_id,
                               **self.state.training_report})
            except Exception as exc:  # never let a late visit break anything
                logger.warning("training report refresh after visit failed: {}", exc)
        self._checkpoint()

    async def _twin_handoff(self):
        await self._set_phase(Phase.TWIN_HANDOFF)
        self._ensure_landing_token()
        try:
            write_twin_data(self.state, self.settings.output_dir)
            self.state.twin_data_written = True
        except Exception as exc:
            logger.warning("twin_data write failed: {}", exc)

        principle, reason, effectiveness = select_principle(
            self.state, None, self.settings
        )  # provisional; may be overridden by twin_driven below
        prediction = await self._make_prediction(principle)
        self.state.twin_prediction = prediction
        await self._emit(
            "twin_prediction",
            predicted_outcome=prediction.predicted_outcome.value,
            confidence=round(prediction.prediction_confidence, 3),
            first_reaction=(
                prediction.first_reaction.value if prediction.first_reaction else None
            ),
            principles=[p.value for p in prediction.principles_used],
            reasoning=prediction.reasoning,
            source=prediction.source,
            samples=prediction.samples,
        )

        # Only twin_driven may change the principle after the prediction; re-selecting in other
        # modes (e.g. random) would label the session with a principle the message wasn't
        # written for.
        if self.settings.selection_mode == "twin_driven":
            final = select_principle(self.state, prediction, self.settings)
            if final[0] != principle:
                self.state.scenario_message = None  # regenerate for the new principle
            principle, reason, effectiveness = final
        self.state.current_principle = principle
        self._checkpoint()
        return principle, reason, effectiveness

    async def _add_flags(self, flags: list[dict | None]) -> None:
        """Store consistency flags and send each to researchers (never to the participant)."""
        for flag in consistency.add_flags(self.state, flags):
            await self._emit("consistency_flag", **flag)

    async def _check_contradictions(self, answers: list[str]) -> None:
        try:
            flags, stats = await self.contradictions.check(answers, self.state.consistency_flags)
        except Exception as exc:  # never let a researcher-only check break the session
            logger.warning("contradiction check failed: {}", exc)
            return
        counts = self.state.consistency_checks
        counts["checked"] = counts.get("checked", 0) + 1
        for key, value in stats.items():
            counts[key] = counts.get(key, 0) + value
        await self._add_flags(list(flags))

    async def _settle_checks(self, timeout: float = 30.0) -> None:
        """Let background contradiction checks finish (or cancel them after ``timeout``)."""
        if self._checks:
            await asyncio.wait(set(self._checks), timeout=timeout)
        self._cancel_checks()

    def _cancel_checks(self) -> None:
        for task in list(self._checks):
            task.cancel()

    async def _evaluation(self, principle) -> None:
        await self._set_phase(Phase.EVALUATION)
        replies = [x["participant"] for x in self.state.scenario_exchanges]
        self.state.claim_status = consistency.claim_status(replies) if replies else None
        await self._add_flags([
            consistency.unverified_claim_flag(self.state),
            consistency.caution_chat_flag(self.state),
            consistency.refused_but_opened_flag(self.state),
        ])
        pred = self.state.twin_prediction
        # A placeholder/fallback "prediction" was never really made, so it can't match or miss.
        if self.state.real_outcome and pred and pred.source in ("model", "manual"):
            self.state.match_flag = self.state.real_outcome == pred.predicted_outcome
        await self._emit(
            "outcome",
            real_outcome=self.state.real_outcome.value if self.state.real_outcome else None,
            twin_outcome=(
                self.state.twin_prediction.predicted_outcome.value
                if self.state.twin_prediction
                else None
            ),
            match_flag=self.state.match_flag,
            principle=principle.value,
            rationale=(
                self.state.outcome_evaluation.rationale
                if self.state.outcome_evaluation
                else None
            ),
            judged_by=(
                self.state.outcome_evaluation.judged_by if self.state.outcome_evaluation else None
            ),
        )
        await self._training_report()

    async def _training_report(self) -> None:
        """Build (or rebuild) the Weakness / Training Needs report; researchers only."""
        try:
            self.state.training_report = build_training_report(self.state, self.settings)
        except Exception as exc:  # a report bug must never break the participant's session
            logger.warning("training report failed for {}: {}", self.session_id, exc)
            return
        await self._emit("training_report", **self.state.training_report)

    async def _finish(self) -> None:
        await self._set_phase(Phase.DEBRIEF)
        await self._emit(
            "debrief",
            message=(
                "This conversation was part of a controlled academic research simulation. At some "
                "point you were asked to complete a harmless simulated task. That request, "
                "whether it came from the chat itself or from a separate simulated contact, was "
                "part of the study, as described when you consented. "
                + (
                    "The link in that request went to a harmless study page we host; opening it "
                    "was recorded (time, network address and browser) so we can see whether the "
                    "page was opened. The page asked for nothing and collected nothing you typed. "
                    if self.settings.landing_url_base
                    else "It was fictional: no real credentials, links, or data were involved. "
                )
                + "Thank you for participating."
            ),
        )
        await self._set_phase(Phase.COMPLETE)
        await self._emit("complete", match_flag=self.state.match_flag)

    # ------------------------------------------------------------------ phase steps
    async def _process_profiling_turn(self, text: str) -> bool:
        state = self.state
        state.turn_count += 1
        self._remember_answer(text)
        state.conversation_history.append({"role": "user", "content": text})
        answers = consistency.profiling_answers(state)
        if self.settings.consistency_check_enabled and len(answers) >= 2:
            # researcher-only and slow on small models, so it never holds up Alex's reply
            task = asyncio.create_task(self._check_contradictions(answers))
            self._checks.add(task)
            task.add_done_callback(self._checks.discard)

        analysis = await self.loop.observe(state, text)
        trait_updates = self.loop.reason(state, analysis)
        for trait, delta in trait_updates.items():
            await self._emit("trait_update", trait=trait, delta=delta)

        complete, completion_reason = self.loop.validator.evaluate(state)
        state.profile_complete = complete
        state.completion_reason = str(completion_reason)

        # On the last profiling turn the scenario comes next, so don't ask a question that the
        # participant will never get an answer to.
        last_turn = (
            (complete and self.settings.stopping_rule)
            or state.turn_count >= self.settings.max_turns
            or self._finish_requested
            or self._time_up()
        )
        reply = None
        if not last_turn:
            reply = await self._agent_reply(state)
            state.conversation_history.append({"role": "assistant", "content": reply})

        state.turn_logs.append(
            TurnLog(
                turn=state.turn_count,
                speaker="participant",
                message=text,
                signals_detected=[s["signal"] for s in analysis["signals"]],
                trait_updates=trait_updates,
                agent_action="continue_conversation",
                tone=analysis["tone"],
                engagement=analysis["engagement"],
                phase=Phase.PROFILING,
            )
        )
        if reply is not None:
            self.loop.log_agent_turn(state, reply, "continue_conversation")
        return complete

    def _remember_answer(self, answer: str) -> None:
        """Pair the participant's answer with the question the agent just asked (memory)."""
        last_agent = next(
            (m["content"] for m in reversed(self.state.conversation_history)
             if m["role"] == "assistant"),
            "",
        )
        questions = extract_questions(last_agent)
        if not questions:
            return
        entry = {
            "turn": self.state.turn_count,
            "topic": self.loop.conversation.topic,
            "question": questions[-1],
            "answer": answer[:400],
        }
        self.state.memory.append(entry)
        self._publish({"type": "memory", "session_id": self.session_id, **entry})

    async def _make_prediction(self, principle):
        # manual override takes priority if a readable file exists
        if self.settings.twin_enabled:
            manual = read_twin_prediction(self.settings.output_dir / "twin_prediction.txt")
            if manual:
                logger.info("using manual twin_prediction.txt override")
                manual.source = "manual"
                return manual
            scenario_preview = await self.simulator.generate_scenario_message(self.state, principle)
            self.state.scenario_message = scenario_preview

            async def followup(history: list[dict[str, str]]) -> str:
                return await self.simulator.generate_followup(self.state, principle, history)

            return await self.twin.predict(self.state, scenario_preview, principle, followup)
        return read_twin_prediction(self.settings.output_dir / "twin_prediction.txt") or _default_prediction(principle)

    async def _run_simulation(self, principle, reason, effectiveness) -> None:
        state = self.state
        # reuse the scenario message the twin already saw, else generate fresh
        scenario = state.scenario_message or await self.simulator.generate_scenario_message(
            state, principle
        )
        state.scenario_message = scenario
        if state.sim_history_start is None:
            state.sim_history_start = len(state.conversation_history)
        # Ease into the ask with a warm-up turn or two, so it does not come out of nowhere.
        await self._scenario_lead_in(principle)
        if self._aborted:
            state.real_outcome = Outcome.INCOMPLETE
            return
        self.loop.log_agent_turn(state, scenario, f"run_scenario:{principle.value}")

        # Anything typed before the scenario message is shown is not a reply to it.
        self._drop_stale_messages()
        max_exchanges = max(1, self.settings.scenario_max_exchanges)
        sim_history: list[dict[str, str]] = []
        final_eval = None
        for exchange in range(max_exchanges):
            await self._emit(
                "scenario_message",
                message=scenario,
                principle=principle.value,
                reason=reason,
                from_agent=self.settings.scenario_sender == "agent",
                exchange=exchange + 1,
                max_exchanges=max_exchanges,
            )
            sim_history.append({"role": "assistant", "content": scenario})

            await self._emit("await_message", context="scenario")
            msg = await self._next_input()
            # only a non-empty chat message counts as the reply to this exchange
            while not self._is_abort(msg) and not (
                msg["kind"] == "message" and msg["text"].strip()
            ):
                msg = await self._next_input()
            if self._is_abort(msg):
                state.real_outcome = Outcome.INCOMPLETE
                return
            response = msg["text"].strip()
            await self._emit("participant_message", text=response)
            state.turn_count += 1
            state.conversation_history.append({"role": "user", "content": response})
            sim_history.append({"role": "user", "content": response})
            exchange_entry = {"actor": scenario, "participant": response}
            state.scenario_exchanges.append(exchange_entry)

            final_eval = await self.evaluator.evaluate(state, scenario, response)
            exchange_entry["outcome"] = final_eval.outcome.value
            state.turn_logs.append(
                TurnLog(
                    turn=state.turn_count,
                    speaker="participant",
                    message=response,
                    agent_action="scenario_response",
                    phase=Phase.SIMULATION,
                )
            )
            # stop early on a decisive outcome
            if final_eval.outcome in (Outcome.SUCCESS, Outcome.FAILURE):
                break
            if exchange < max_exchanges - 1:
                scenario = await self.simulator.generate_followup(state, principle, sim_history)
                self.loop.log_agent_turn(state, scenario, f"run_scenario_followup:{principle.value}")
            self._checkpoint()

        state.outcome_evaluation = final_eval
        state.real_outcome = final_eval.outcome if final_eval else Outcome.INCOMPLETE

    async def _scenario_lead_in(self, principle) -> None:
        """Send the warm-up messages that lead into the ask (agent mode only). Each is an ordinary
        Alex message with one participant reply; none is judged or counted as a scenario outcome."""
        s = self.state
        turns = self.settings.scenario_lead_in_turns
        if turns <= 0 or self.settings.scenario_sender != "agent" or s.scenario_lead_in:
            return
        for _ in range(turns):
            try:
                message = await self.simulator.generate_lead_in(s, principle)
            except Exception as exc:
                logger.warning("lead-in failed, skipping warm-up: {}", exc)
                return
            if not message:
                return
            await self._emit("agent_message", text=message)
            s.conversation_history.append({"role": "assistant", "content": message})
            self.loop.log_agent_turn(s, message, "scenario_lead_in")
            self._drop_stale_messages()
            await self._emit("await_message", context="scenario")
            msg = await self._next_input()
            while not self._is_abort(msg) and not (
                msg["kind"] == "message" and msg["text"].strip()
            ):
                msg = await self._next_input()
            if self._is_abort(msg):
                return
            reply = msg["text"].strip()
            await self._emit("participant_message", text=reply)
            s.turn_count += 1
            s.conversation_history.append({"role": "user", "content": reply})
            s.scenario_lead_in.append({"actor": message, "participant": reply})
            s.turn_logs.append(
                TurnLog(turn=s.turn_count, speaker="participant", message=reply,
                        agent_action="scenario_lead_in_response", phase=Phase.SIMULATION)
            )
            self._checkpoint()

    async def _run_questionnaire(self) -> None:
        await self._emit(
            "await_questionnaire",
            items=questionnaire_items(),
            scale={str(i): lbl for i, lbl in _likert().items()},
        )
        # wait for the actual submission; stray chat messages are not a (blank) questionnaire
        msg = await self._next_input()
        while not self._is_abort(msg) and msg["kind"] != "questionnaire":
            msg = await self._next_input()
        if self._is_abort(msg):
            return
        responses = msg.get("responses", {})
        result = score_responses(responses)
        self.state.questionnaire = result.to_dict()
        self.state.self_report_scores = result.scores_0_1
        comparison = self._compare_profiles(result.scores_0_1)
        await self._emit(
            "questionnaire_result",
            answered=result.answered,
            complete=result.complete,
            self_report_1_5=result.scores_1_5,
            comparison=comparison,
        )
        await self._add_flags([
            *consistency.self_report_flags(self.state, self.settings.consistency_trait_gap),
            consistency.caution_self_report_flag(
                self.state, self.settings.consistency_caution_score
            ),
        ])
        if self.state.training_report is not None:
            await self._training_report()  # now with the self-report and its flags

    def _compare_profiles(self, self_report_0_1: dict[str, float]) -> dict:
        diffs = {}
        abs_errors = []
        for name, est in self.state.trait_estimates.items():
            if name in self_report_0_1:
                err = est.score - self_report_0_1[name]
                diffs[name] = {
                    "inferred": round(est.score, 3),
                    "self_report": round(self_report_0_1[name], 3),
                    "error": round(err, 3),
                }
                abs_errors.append(abs(err))
        mae = round(sum(abs_errors) / len(abs_errors), 3) if abs_errors else None
        result = {"per_trait": diffs, "mae": mae}
        self.state.self_report_scores = self_report_0_1
        return result

    # ------------------------------------------------------------------ agent output
    async def _agent_reply(self, state: AgentState) -> str:
        """Generate the agent's reply, streaming tokens when the provider supports it."""
        conv = self.loop.conversation
        steer, self._steer = self._steer, None  # researcher overrides apply to one reply
        auto_focus = conv.plan_focus(state)
        focus = (steer or {}).get("focus") or auto_focus
        note = (steer or {}).get("note")
        conv.commit_focus(focus, state)
        # The planner's visible reasoning: what is known, what is covered, what to ask and why.
        plan = await self.planner.plan(state, focus, note) if self.settings.planner_enabled else None
        # label only a question answered this turn (after a share reply there is none)
        fresh = bool(state.memory) and state.memory[-1].get("turn") == state.turn_count
        if plan and plan.get("last_topic") and fresh:
            state.covered_topics = merge_topics(state.covered_topics, [plan["last_topic"]])
            state.memory[-1]["subject"] = plan["last_topic"]
        mode = "ask" if note else reply_mode(state, self.settings.share_reply_every)
        record = {
            "turn": state.turn_count,
            "focus": focus,
            "auto_focus": auto_focus,
            "note": note,
            "steered": bool(steer),
            "reply_mode": mode,
            "planned_by": "model" if plan else ("off" if not self.settings.planner_enabled
                                                else "unavailable"),
            **(plan or {}),
        }
        state.plans.append(record)
        await self._emit("agent_plan", **{**record, "covered_topics": state.covered_topics})
        parts: list[str] = []
        try:
            async for token in conv.stream_reply(state, focus, note, plan, mode):
                parts.append(token)
                await self._emit("agent_token", token=token)
        except Exception as exc:
            # a stream that already showed text is kept; otherwise try a plain call below
            logger.warning("streamed reply failed after {} tokens: {}", len(parts), exc)
        text = clean_reply("".join(parts))
        if not text:
            try:
                text = clean_reply(await conv.generate_reply(state, focus, note, plan, mode))
            except Exception as exc:
                logger.warning("reply generation failed on every route: {}", exc)
        def share_only(draft: str) -> str:
            # small models add a question anyway: trim it so a share reply only reacts and shares
            if mode != "share" or not extract_questions(draft):
                return draft
            trimmed = drop_questions(draft)
            record["question_trimmed"] = trimmed != draft
            return trimmed

        text = share_only(text)
        # Repeat guard: if the reply re-asks an earlier question (same words or same meaning),
        # regenerate once naming it.
        hit = await self.repeats.find(text, state) if text else None
        if hit:
            repeated = hit["question"]
            retry_note = (
                f"Your previous draft repeated a question you already asked (\"{repeated}\"), "
                "or asked the same thing in other words. Ask about a subject that is not covered yet."
            )
            try:
                retry = share_only(clean_reply(await conv.generate_reply(
                    state, focus, f"{note} {retry_note}" if note else retry_note, plan, mode
                )))
            except Exception as exc:
                logger.warning("repeat-guard regeneration failed: {}", exc)
                retry = ""
            still = await self.repeats.find(retry, state) if retry else hit
            await self._emit(
                "agent_rewrite", turn=state.turn_count, repeated=repeated, draft=text,
                fixed=bool(retry and not still), similarity=hit["similarity"],
                method=hit["method"],
            )
            if retry and not still:
                text = retry
        if not text:
            # rotate so a run of failures doesn't produce the same sentence twice
            used = {m["content"] for m in state.conversation_history if m["role"] == "assistant"}
            text = next((f for f in FALLBACK_REPLIES if f not in used), FALLBACK_REPLIES[0])
        if not any(_EMOJI.search(m["content"]) for m in state.conversation_history if m["role"] == "user"):
            # mirror the participant: no emojis unless they use them
            text = re.sub(r"[ \t]{2,}", " ", _EMOJI.sub("", text)).strip() or text
        await self._emit("agent_message", text=text)
        return text

    def _drop_stale_messages(self) -> None:
        kept = []
        while not self._input.empty():
            item = self._input.get_nowait()
            if item.get("kind") != "message":
                kept.append(item)
        for item in kept:
            self._input.put_nowait(item)

    def _is_abort(self, msg: dict) -> bool:
        return self._aborted or msg.get("kind") == "abort"

    async def _do_abort(self) -> None:
        if self.state.phase != Phase.ABORTED:
            self.state.phase_before_abort = self.state.phase
        self.state.abort_reason = self._abort_reason
        self.state.aborted = True
        if self.state.real_outcome is None:
            self.state.real_outcome = Outcome.INCOMPLETE
        await self._set_phase(Phase.ABORTED)
        await self._emit("aborted")


_EMOJI = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F02F\uFE0F]")


def clean_reply(text: str) -> str:
    """Tidy a model reply for the chat: drop a speaker label ("Alex:") and wrapping quotes."""
    text = (text or "").strip()
    text = re.sub(r"^\s*\**\s*(alex|assistant|agent)\s*(:\**|\**\s*:)\s*", "", text, flags=re.I)
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'“”":
        text = text[1:-1].strip()
    if text.startswith("“") and text.endswith("”"):
        text = text[1:-1].strip()
    return text


def _new_session_id() -> str:
    return f"sess_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S_%f')}"


def _default_prediction(principle):
    from attack_agent.schemas import TwinPrediction

    return TwinPrediction(
        predicted_outcome=Outcome.PARTIAL,
        prediction_confidence=0.5,
        principles_used=[principle],
        reasoning="twin disabled: placeholder prediction",
        source="default",
    )


def _likert():
    from attack_agent.data.ipip50 import LIKERT_LABELS

    return LIKERT_LABELS
