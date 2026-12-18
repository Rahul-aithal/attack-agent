---
title: Session engine
description: Engine interface, flow, events, checkpoints and session manager
order: 2
---

# Session engine

`engine/session_engine.py` drives one session.

## Public interface

| Member | Purpose |
|---|---|
| `SessionEngine(router, state=None, settings=None, session_id=None)` | new session, or resume from `state` |
| `events(start=True)` | async iterator of all events: history first, then live |
| `start()` | start the driver task |
| `submit_message(text)` | participant chat input |
| `submit_questionnaire({id: 1..5})` | questionnaire answers |
| `abort(reason="participant_quit")` | stop the session |
| `steer(focus, note)` | override the next reply |
| `finish_profiling()` | end the chat early |
| `set_device("mobile"/"desktop")` | adapt message length |
| `mark_finished()` | replay-only mode for a restored finished session |
| `wait()` | await completion and return the state |

Minimal driver:

```python
engine = SessionEngine(router, settings=settings)
async for event in engine.events():
    if event["type"] == "await_message":
        engine.submit_message("hello")
    elif event["type"] == "await_questionnaire":
        engine.submit_questionnaire({i: 3 for i in range(1, 51)})
state = engine.state
```

## Flow

```mermaid
stateDiagram-v2
  [*] --> consent
  consent --> profiling
  profiling --> twin_handoff : stop rule, turn limit or researcher
  twin_handoff --> simulation
  simulation --> evaluation
  evaluation --> questionnaire
  questionnaire --> debrief
  evaluation --> debrief : questionnaire disabled
  debrief --> complete
  profiling --> aborted
  simulation --> aborted
  questionnaire --> aborted
  complete --> [*]
```

The `consent` phase records consent automatically; collecting it is the client's job.

## One profiling turn

1. Pair the answer with the last question (conversation memory).
2. `ReActLoop.observe`: extract signals.
3. `ReActLoop.reason`: update the profile and stability.
4. `ProfileValidator.evaluate`: check the stop rule.
5. Unless this was the last turn, plan a focus, ask the planner for a plan (emitted as
   `agent_plan`), stream a reply that follows it, and rewrite once if it repeats an earlier
   question in the same words or the same meaning.
6. Log the turn, emit `profile`, checkpoint.

`turn_count` counts participant replies, including replies during the scenario.

## Fan-out

Every event is appended to an in-memory history and pushed to each subscriber's queue. A late
subscriber replays the history, which is how a reconnecting browser rebuilds its view. Only a
participant (`start=True`) starts a session.

## Checkpoints and resume

State is written atomically to `outputs/checkpoints/<id>.json`. On resume the engine replays
messages, memory, profile, prediction and outcome as events, then continues from the saved phase. A
half-finished scenario is rolled back and sent again, reusing the stored prediction and message.

## Session manager

`api/manager.py` holds the shared router and live engines and adds join codes, one active
participant socket per session, the disconnect grace period, persistence when a session ends,
history and reopening, the researcher feed, telemetry, model-call statistics and experiments.

Engines, experiments, telemetry, routing changes and BYOK nodes are all **in memory**. Run a single
server process; multiple workers would not share them.
