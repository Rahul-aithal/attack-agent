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

From the second answer on, each answer is also checked in the background for a contradiction with
earlier ones (see [Consistency flags](#consistency-flags)); the reply never waits for it.
6. Log the turn, emit `profile`, checkpoint.

`turn_count` counts participant replies, including replies during the scenario.

## Consistency flags

`engine/consistency.py` raises **flags with evidence for the researcher, never verdicts**: text
cannot show whether someone is lying. Each flag is stored in `state.consistency_flags`, sent as a
researcher-only `consistency_flag` event, replayed on resume, and saved in the session's
`config_snapshot` (no new columns).

| Kind | When | Evidence |
|---|---|---|
| `contradiction` | the newest chat answer conflicts with an earlier one (see below) | both quotes |
| `self_report_gap` | after the questionnaire, a trait's IPIP-50 and inferred scores differ by at least `consistency_trait_gap` (0.3 on the 0-1 scale); traits with no chat evidence are skipped | both scores, and the message behind the strongest evidence in the inferred direction |
| `caution_vs_outcome` | the outcome is SUCCESS and they described themselves as careful in the chat (word patterns such as "careful", "never click", "scam"), or rated conscientiousness at least `consistency_caution_score` (0.7) | the chat quotes or the score, and the scenario reply |
| `unverified_claim` | the outcome is SUCCESS and a scenario reply says it is done ("done", "opened it", "all set") but no reply has a number | the reply |

`state.claim_status` records the scenario replies as `number_given`, `claimed_not_verified` or
`no_claim`. A number is not checked against anything: the task is simulated.

### Contradiction check

`ContradictionChecker` runs on the `planner` route (the judge's model unless `planner` has its
own) as a background task after each chat answer, so it covers the last answer too and never
delays Alex. Pending checks get up to 30 seconds when profiling ends, before the twin handoff; an
abort cancels them. A flag needs three steps to pass:

1. **Find**: the model sees up to 20 earlier answers and the newest one and copies any conflicting
   pair word for word.
2. **Ground**: both quotes must appear in the participant's messages (case and punctuation
   aside, at least two words), `latest` in the newest answer and `earlier` in an earlier one.
3. **Verify**: the model sees only the two quotes and labels them `fit`,
   `different_situations` or `contradiction`; only `contradiction` is kept.

The find step alone is not enough: in live tests on 18 December 2026, `gemma3:4b` and
`llama3.2:3b` proposed a pair for every chat, including chats with no contradiction. With the
verify step `gemma3:4b` kept 3 of 6 real contradictions and 0 of 6 false ones; `llama3.2:3b` kept
none of either. Missing a contradiction is the safer error. The counts (`checked`, `found`,
`ungrounded`, `rejected`) are stored in `state.consistency_checks` and shown in the session
report. Asking the planner for contradictions as one more item in its prompt was tried first and
found none on either model.

## Weakness / Training Needs report

`engine/training.py` builds the report the study is for: where targeted security training would
help this participant. It is built when the outcome is known (`training_report` event, researcher
only), rebuilt after the questionnaire, stored in `state.training_report` and the
`config_snapshot`, and shown on the dashboard and in the session report.

It makes **no model call**: everything comes from the session, so nothing can be invented. Every
weakness and strength quotes session text (a participant message, or the simulated request it
answered), and `tests/test_training.py` checks every quote against the session.

| Field | Content |
|---|---|
| `personality_summary` | per trait: 1-5 score, `level` (high at `training_trait_level` 0.65 or more, low at 0.35 or less), confidence, `uncertain`, self-report once known; and a one-line `text` |
| `scenario_result` | principle and its plain label, real outcome, real first reaction, number of exchanges, `claim_status`, `judged_by`, `summary` |
| `twin_prediction` | predicted outcome, `source`, `reliable` (`model` or `manual` only), `match`, and `gap`: matched, more susceptible or more resistant than predicted; no comparison when the prediction is `degenerate`, `fallback` or `default` |
| `key_weaknesses` | each with `area`, `evidence` (list of `label`, `quote`), `related_traits`, `training_suggestion`, `basis`, `priority`, and sometimes `note` |
| `strengths` | each with `area` and `evidence` |
| `recommended_training_focus` | up to three training lines, from the highest-priority weaknesses; a general refresher if none |
| `caveats` | what limits the report: trait items are hypotheses, unusable twin, keyword-rule judging, unverified claim, steering, consistency flags |

Weaknesses have one of two bases:

- **`observed`** (from the scenario replies): acted on the request (named after the appeal used),
  gave in after a follow-up, gave a number, said they opened the page (all `high`); left the
  request open after hesitating (`medium`). `related_traits` lists the traits the strategy map
  links to the principle used, where the score passes the row's threshold.
- **`trait_hypothesis`**: a risk the persuasion literature links to a confident trait score
  (confidence at least `trait_confidence_threshold`), for example high agreeableness and
  "wanting to help can override caution". Each needs a quote from the message behind the
  strongest evidence for that trait, or it is left out. These are `medium`, or `low` with a note
  when the participant refused in the scenario. The links are unverified hypotheses, like the
  strategy map.

Strengths come from refusing, holding firm after a follow-up, hesitating, asking who is asking,
calling it suspicious, and (unless they did the task) confident high conscientiousness or cautious
habits described in the chat.

## Fan-out

Every event is appended to an in-memory history and pushed to each subscriber's queue. A late
subscriber replays the history, which is how a reconnecting browser rebuilds its view. Only a
participant (`start=True`) starts a session.

## Checkpoints and resume

State is written atomically to `outputs/checkpoints/<id>.json`. On resume the engine replays
messages, memory, profile, consistency flags, prediction, outcome and training report as events, then continues from the saved phase. A
half-finished scenario is rolled back and sent again, reusing the stored prediction and message.

## Session manager

`api/manager.py` holds the shared router and live engines and adds join codes, one active
participant socket per session, the disconnect grace period, persistence when a session ends,
history and reopening, the researcher feed, telemetry, model-call statistics and experiments.

Engines, experiments, telemetry, routing changes and BYOK nodes are all **in memory**. Run a single
server process; multiple workers would not share them.
