---
title: Events
description: Every session event and its fields
order: 3
---

# Events

Every engine event has `type` and `session_id`.

## Sent to everyone

| `type` | Fields | Meaning |
|---|---|---|
| `phase_change` | `phase` | new [phase](../user-manual/index.md#session-phases) |
| `agent_message` | `text` | final reply; replaces the streamed text |
| `participant_message` | `text` | echo of accepted input |
| `await_message` | `context`: `profiling` or `scenario` | input expected |
| `scenario_message` | `message`, `principle`, `reason`, `from_agent`, `exchange`, `max_exchanges`; on replay only `message`, `resumed` | the simulated request |
| `outcome` | `real_outcome`, `twin_outcome`, `match_flag`, `principle`, `rationale`, `judged_by` | evaluation |
| `await_questionnaire` | `items`, `scale` | questionnaire expected |
| `questionnaire_result` | `answered`, `complete`, `self_report_1_5`, `comparison` | scores |
| `debrief` | `message` | debrief text |
| `complete` | `match_flag` | finished |
| `aborted` | `reason` on replay only | ended early |
| `resumed` | `phase` | history replay finished |
| `error` | `message` | session failed |

## Researcher only

| `type` | Fields | Meaning |
|---|---|---|
| `agent_token` | `token` | streaming fragment of a reply; researcher only because the final `agent_message` can differ (a share reply's question is trimmed) |
| `trait_update` | `trait`, `delta` | score change |
| `profile` | `turn`, `traits`, `stability`, `avg_confidence`, `progress` | profile snapshot |
| `profiling_end` | `reason` (`stop_rule`, `max_turns`, `time_limit`, `researcher`), `replies`, `seconds` | the profiling chat ended |
| `agent_plan` | `turn`, `focus`, `auto_focus`, `note`, `steered`, `reply_mode` (`ask` or `share`), `question_trimmed` (share replies only, after the reply), `planned_by`, and when the planner ran `goal`, `next_question`, `reasoning`, `known`, `hypotheses`, `last_topic`; always `covered_topics` | the agent's plan for the next reply |
| `memory` | `turn`, `topic`, `question`, `answer` | answered question |
| `agent_rewrite` | `turn`, `repeated`, `draft`, `fixed`, `similarity`, `method` (`words` or `meaning`) | repeat guard fired |
| `twin_prediction` | `predicted_outcome`, `confidence`, `first_reaction`, `principles`, `reasoning`, `source`, `samples` | prediction (`source` `degenerate` or `fallback` is not a real prediction) |
| `intervention` | `kind` (`steer` or `finish_profiling`), `turn`, `phase`, `at`, `focus`, `note` | researcher action |
| `landing_visit` | `count`, `at`, `ip`, `ua` | the opt-in real study link was opened (see [Real link](../developer-manual/scenario-and-twin.md#real-link-opt-in)) |
| `training_report` | `personality_summary`, `scenario_result`, `twin_prediction`, `key_weaknesses`, `strengths`, `recommended_training_focus`, `caveats`, `includes_self_report` | the Weakness / Training Needs report; sent after the outcome and again after the questionnaire (see [the report](../developer-manual/session-engine.md#weakness--training-needs-report)) |
| `consistency_flag` | `id`, `kind` (`contradiction`, `self_report_gap`, `caution_vs_outcome`, `unverified_claim`), `turn`, `summary`, `evidence` (list of `label`, `quote`), `traits`, `source` | a point worth a second look, with its evidence; never a verdict (see [Consistency flags](../developer-manual/session-engine.md#consistency-flags)) |

`progress.time_limit_seconds`, `seconds_left` and `deadline_at` are `null` when there is no time
limit. `time_bound` is true when the clock, not the stop rule, is expected to end the chat; the
expected replies and seconds are then capped by the time left.

## Examples

```json
{"type": "profile", "session_id": "sess_…", "turn": 1, "stability": 0.5, "avg_confidence": 0.116,
 "traits": {"openness": {"score": 0.5, "score_1_5": 3.0, "confidence": 0.0, "evidence_count": 0}},
 "progress": {"overall": 0.5, "max_turns": 30, "stopping_rule": true,
   "expected_turns_left": 7, "expected_seconds_left": 315, "seconds_per_turn": 45,
   "converging": true, "time_limit_seconds": 900, "seconds_elapsed": 52, "seconds_left": 848,
   "deadline_at": "2026-11-30T11:14:08+00:00", "time_bound": false,
   "checks": {"turns": {"value": 1, "target": 8, "progress": 0.125},
     "traits_ready": {"value": 0, "target": 4, "progress": 0.0, "per_trait_target": 0.5},
     "confidence": {"value": 0.116, "target": 0.55, "progress": 0.21},
     "stability": {"value": 0.5, "target": 0.75, "progress": 0.667}}}}
```

```json
{"type": "scenario_message", "session_id": "sess_…", "message": "By the way, …",
 "principle": "authority", "reason": "literature_map: …", "from_agent": true,
 "exchange": 1, "max_exchanges": 2}
```

```json
{"type": "consistency_flag", "session_id": "sess_…", "id": 1, "kind": "contradiction",
 "turn": 6, "summary": "planning: always vs never", "traits": [], "source": "planner",
 "evidence": [{"label": "turn 2", "quote": "I always plan ahead"},
              {"label": "turn 6", "quote": "I never plan anything"}]}
```

```json
{"type": "questionnaire_result", "session_id": "sess_…", "answered": 50, "complete": true,
 "self_report_1_5": {"openness": 3.4},
 "comparison": {"mae": 0.129, "per_trait": {"openness": {"inferred": 0.5, "self_report": 0.6, "error": -0.1}}}}
```
