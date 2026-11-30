---
title: Known issues
description: Bugs and limitations affecting results, privacy and usability
order: 10
---

# Known issues

State of the code on 26 November 2026. Remove a row when you fix it.

## Affects research results

| Issue | Where | Suggested fix |
|---|---|---|
| `twin_driven` picks the same principle as `literature_map` for model predictions, because the twin echoes the principle it was given | `engine/twin.py`, `strategy_selector.py` | have the twin recommend a principle |
| The `commitment_consistency` row never fires: an earlier conscientiousness row with a lower threshold always wins | `strategy_map.yaml`, `_from_map` | prefer the highest satisfied threshold |
| `beta_prior_alpha` and `beta_prior_beta` are unused; estimates start at 1/1 | `state.py` | pass them in `init_traits` |
| Keyword matching is by substring | `signal_extractor.py` | match on word boundaries |
| `trait_snapshots` stores final confidence on every row | `repository.py` | keep a confidence history |
| A manual prediction file applies to every session | `session_engine.py` | key it by session |
| Strategy-map citations are unverified | `strategy_map.yaml` | check each source before publishing |

## Security and privacy

The server is designed for a trusted study network.

| Issue | Effect |
|---|---|
| Live steering events (type `steer` / `finish_profiling`) bypass the researcher-only filter | the participant's connection receives the focus and note; fix `_log_intervention` so `kind` does not overwrite `type` |
| Session stream, `/abort` and `/questionnaire` need no token | anyone with a session ID can act as the participant |
| Participant streams hide live trait events but still carry `scenario_message` (principle and reason), `outcome` (twin prediction) and `questionnaire_result` (inferred scores) | visible in browser developer tools |
| `GET /sessions/{id}` returns outcome and match without a token | minor disclosure |
| Join codes are not rate-limited | codes could be guessed on an open network |
| Plain HTTP; CORS allows `*` | do not expose to the internet |
| Admin token accepted as a query parameter | it can appear in logs and browser history |
| Deletion leaves some files and unsaved sessions | see [Deleting data](../user-manual/reports-and-data.md#deleting-data) |
| Safety filter is pattern-based and covers scenario messages only | see [Safety filter](scenario-and-twin.md#safety-filter) |

## Usability and robustness

| Issue | Where |
|---|---|
| A badly formed route in `PUT /routing` returns 500 | `api/manager.py` |
| `PUT /routing` silently drops unknown nodes and still reports success | `router.set_route` |
| `public_sessions=false` also blocks researcher session creation | `api/app.py` |
| API keys in `.env` are not seen by `api_key_env` | `router.from_config` |
| Vite dev proxy is incomplete | `web/vite.config.ts` |
| Dashboard experiments are never attached to dashboard sessions | `Researcher.tsx` |
| Terminal client hangs after an empty line or `/status` during the scenario | `cli/chat.py` |
| Terminal help says skipped questionnaire items count as 3; they are omitted | `cli/chat.py` |
| `attack-agent-eval --personas` has no effect; all personas run unless `--persona` is given | `evaluation/run.py` |
| 18 mypy errors | `reports.py`, `api/` and others |
