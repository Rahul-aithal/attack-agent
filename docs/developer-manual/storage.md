---
title: Storage and data model
description: Checkpoints, SQLite tables and schema changes
order: 6
---

# Storage and data model

Two stores serve different purposes.

| Store | Written | Purpose |
|---|---|---|
| Checkpoint JSON (`storage/checkpoints.py`) | at creation, after turns and phase changes | resume |
| SQLite or Neon (`storage/repository.py`) | when a session completes or aborts | analysis, reports, export |

Persisting replaces any earlier rows for the session, so it is safe to repeat. Calls from async code
use `asyncio.to_thread`.

## Using Neon

SQLite is the default. To save to [Neon](https://neon.com) (hosted Postgres) instead, put the
connection string from the Neon dashboard in `.env` on the server machine:

```bash
ATTACK_AGENT_NEON_URL=postgresql://user:password@ep-example.region.aws.neon.tech/neondb?sslmode=require
```

Then choose it for one run, or set `ATTACK_AGENT_DATABASE=neon` in `.env` to keep it:

```bash
ATTACK_AGENT_DATABASE=neon bash run.sh serve
```

- Tables are created on first connection. `serve` refuses to start if the database cannot be
  opened.
- The same variable selects the database for `chat`, `eval` and `analysis`.
- **Nothing is copied between databases.** Each shows only the sessions saved to it.
- Checkpoints, including the chat, stay on the server machine either way.
- A failed save is retried twice. If it still fails, the server logs that the session was not saved
  and keeps its checkpoint.

> [!CAUTION]
> With Neon, research data is stored by an outside provider. The consent screen says so
> automatically. Check that your ethics approval allows it before collecting data.

## Tables

```mermaid
erDiagram
  participants ||--o{ sessions : owns
  sessions ||--o{ turns : has
  sessions ||--o{ evidence : has
  sessions ||--o{ trait_snapshots : has
  sessions ||--o{ predictions : has
  sessions ||--o{ outcomes : has
  sessions ||--o{ questionnaires : has
  sessions ||--o{ llm_calls : has
```

| Table | Columns |
|---|---|
| `participants` | `id`, `label`, `created_at`, `is_synthetic`, `known_traits` |
| `sessions` | `id`, `participant_id`, `experiment_id`, `started_at`, `ended_at`, `phase`, `turn_count`, `completion_reason`, `profile_stability`, `selection_mode`, `principle`, `real_outcome`, `twin_outcome`, `match_flag`, `aborted`, `inferred_profile`, `inferred_confidence`, `self_report_profile`, `config_snapshot` |
| `turns` | `session_id`, `turn`, `speaker`, `message`, `phase`, `tone`, `engagement`, `signals` |
| `evidence` | `session_id`, `trait`, `direction`, `signal`, `interpretation`, `evidence_strength`, `conversation_turn` |
| `trait_snapshots` | `session_id`, `turn`, `trait`, `score`, `confidence` |
| `predictions` | `session_id`, `predicted_outcome`, `confidence`, `principles`, `reasoning` |
| `outcomes` | `session_id`, `outcome`, `confidence`, `rationale`, `resistance_signals` |
| `questionnaires` | `session_id`, `answered`, `complete`, `responses`, `scores_1_5`, `scores_0_1` |
| `llm_calls` | `session_id`, `role`, `node`, `model`, `kind`, `latency_ms`, `ok`, `parse_ok`, `error`, `created_at` |
| `researchers` | `username`, `password_hash` (scrypt), `role`, `created_at` |
| `auth_sessions` | `token`, `username`, `role`, `created_at`, `expires_at` |

> [!NOTE]
> In `trait_snapshots`, `turn` numbers that trait's score updates (not conversation turns), and
> `confidence` repeats the **final** confidence on every row. Do not use it for confidence-over-time
> plots.

`config_snapshot` records the settings and routing, and from the server also device, memory, twin
samples, `judged_by`, `profiling_end`, `chat_seconds`, `researcher_steered`, `interventions`, `consistency_flags`, `consistency_checks`, `claim_status`, `scenario_lead_in`,
`landing_visited`, `landing_visits` and `training_report`. Evaluation runs store a smaller
snapshot plus the persona's `known_traits`.

## Repository functions

`get_engine`, `ensure_participant`, `persist_session`, `delete_session`,
`delete_participant_data`, `export_session`, `export_sessions_csv`, `write_json_export`.

## Schema changes

There are **no migrations**. `create_all` creates missing tables but never adds columns. When you
change a model, start a new database or alter the old one by hand, after backing it up. New
`AgentState` fields need defaults so old checkpoints still load; a checkpoint that fails validation
is ignored.
