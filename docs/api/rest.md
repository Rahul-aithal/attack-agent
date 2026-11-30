---
title: HTTP endpoints
description: Every HTTP route with requests and responses
order: 1
---

# HTTP endpoints

## Index

| Method and path | Auth | Purpose |
|---|---|---|
| [`GET /health`](#get-health) | public | liveness |
| [`GET /questionnaire`](#get-questionnaire) | public | questionnaire items |
| [`POST /sessions`](#post-sessions) | public | create a session |
| [`GET /join/{code}`](#get-joincode) | public | resolve a join code |
| [`GET /sessions/{id}`](#get-sessionsid) | public, more with token | session summary |
| [`POST /sessions/{id}/questionnaire`](#post-sessionsidquestionnaire) | public | submit answers |
| [`POST /sessions/{id}/abort`](#post-sessionsidabort) | public | abort |
| [`GET /sessions`](#get-sessions) | admin | sessions in memory |
| [`GET /sessions/history`](#get-sessionshistory) | admin | all sessions |
| [`POST /sessions/{id}/reopen`](#post-sessionsidreopen) | admin | resume |
| [`GET /sessions/{id}/export`](#get-sessionsidexport) | admin | full JSON export |
| [`GET /sessions/{id}/report`](#get-sessionsidreport) | admin | session report |
| [`GET /report`](#get-report) | admin | study report |
| [`GET /export.csv`](#get-exportcsv) | admin | CSV of sessions |
| [`DELETE /sessions/{id}`](#delete-sessionsid) | admin | delete a session |
| [`DELETE /participants/{id}`](#delete-participantsid) | admin | delete a participant's data |
| [`GET /nodes`](#get-nodes) | admin | node health |
| [`PUT /routing`](#put-routing) | admin | change a role's routes |
| [`POST /byok`](#post-byok) | admin | add or replace a node |
| [`POST /telemetry`](#post-telemetry) | admin | push machine stats |
| [`GET /telemetry`](#get-telemetry) | admin | machines and model calls |
| [`GET /experiments`](#get-experiments) | admin | list experiments |
| [`POST /experiments`](#post-experiments) | admin | create an experiment |

`GET /` serves the web UI, or a small JSON notice if it has not been built.

## Public

### `GET /health`

```json
{"status": "ok", "roles": ["agent", "extractor", "twin", "judge", "sim_participant"]}
```

It does not check the model nodes.

### `GET /questionnaire`

```json
{"items": [{"id": 1, "text": "Am the life of the party."}, "…50 items"]}
```

### `POST /sessions`

| Field | Type | Default | Notes |
|---|---|---|---|
| `consent` | bool | `true` | `false` is rejected. Send it only after real consent. |
| `participant_id` | string or null | null | pseudonymous ID |
| `experiment_id` | string or null | null | ID from `POST /experiments` |
| `config` | object or null | null | extra metadata saved in `config_snapshot`; does **not** change behaviour |

```json
{"session_id": "sess_20261126_114336_788022", "join_code": "R7BRGK"}
```

`400` consent missing · `403` public sessions disabled.

### `GET /join/{code}`

Case, spaces and dashes are ignored. A session that timed out is reopened by this call.

```json
{"session_id": "sess_…", "join_code": "R7BRGK", "finished": false, "reason": null, "resumed": false}
```

If finished, `reason` is `"complete"` or `"left"` (and `resumed` may be absent). `404` unknown code.

### `GET /sessions/{id}`

Only sessions currently in server memory.

```json
{"session_id": "sess_…", "phase": "complete", "turn_count": 4,
 "real_outcome": "PARTIAL", "match_flag": true, "aborted": false}
```

With the admin token it also returns:

```json
{"profile": {"openness": {"score": 0.5, "confidence": 0.0}}, "stability": 0.793,
 "self_report": {"openness": 0.6}}
```

`404` not found.

### `POST /sessions/{id}/questionnaire`

```json
{"responses": {"1": 4, "2": 2}}
```

Returns `{"status": "accepted"}`. This queues the answers; they take effect only in the
questionnaire phase. Invalid items are ignored. `404` not live.

### `POST /sessions/{id}/abort`

Returns `{"status": "aborting"}`. `404` not live.

## Sessions (admin)

### `GET /sessions`

Newest first.

```json
{"sessions": [{
  "session_id": "sess_…", "join_code": "R7BRGK", "participant_connected": false,
  "phase": "complete", "turn_count": 4, "participant_messages": 4, "agent_messages": 4,
  "max_turns": 2, "questionnaire_answered": 50, "questionnaire_submitted": true,
  "questionnaire_total": 50, "interventions": 0,
  "progress": {"overall": 1.0, "expected_turns_left": 0, "expected_seconds_left": 0},
  "device": null, "finished": true, "participant_id": "P01"}]}
```

`phase` is `waiting` until a participant has connected.

### `GET /sessions/history`

Live, checkpointed and saved sessions.

```json
{"sessions": [{
  "session_id": "sess_…", "join_code": "R7BRGK", "started_at": "2026-11-26T11:43:36+00:00",
  "phase": "complete", "status": "complete", "aborted": false, "abort_reason": null,
  "participant_messages": 4, "real_outcome": "PARTIAL", "match_flag": true, "device": null,
  "steered": false, "has_checkpoint": true, "saved": true, "live": false, "resumable": false}]}
```

`status` is `live`, `complete`, `aborted` or `interrupted`.

### `POST /sessions/{id}/reopen`

```json
{"session_id": "sess_…", "join_code": "R7BRGK", "phase": "profiling"}
```

A completed session is returned unchanged. `404` no live session or checkpoint.

## Data (admin)

### `GET /sessions/{id}/export`

```json
{"session": {"…": "sessions row"}, "turns": [], "evidence": [], "trait_snapshots": [],
 "predictions": [], "outcomes": [], "questionnaires": [], "llm_calls": []}
```

See [tables](../developer-manual/storage.md#tables). `404` not saved yet.

### `GET /sessions/{id}/report`

`?format=md` (default, `text/markdown`) or `?format=pdf` (`application/pdf`). `404` not saved yet.

### `GET /report`

`?format=md|pdf`, `?synthetic=true` to include simulated participants.

### `GET /export.csv`

One row per saved session: `id, participant_id, experiment_id, selection_mode, principle,
turn_count, profile_stability, real_outcome, twin_outcome, match_flag, aborted,
completion_reason`, then `inferred_<trait>` and `self_<trait>` (0–1).

### `DELETE /sessions/{id}`

Removes database rows and the checkpoint. `{"deleted": true}`, or `false` if nothing existed.

### `DELETE /participants/{id}`

`{"deleted_sessions": 2}`. Covers saved sessions and their checkpoints. See
[limits](../user-manual/reports-and-data.md#deleting-data).

## Models and monitoring (admin)

### `GET /nodes`

Forces a fresh health check.

```json
{"nodes": [{"node": "local", "kind": "ollama", "url": "http://localhost:11434",
  "has_key": false, "healthy": true, "models_expected": ["llama3.2:3b"],
  "models_missing": [], "roles": ["agent", "extractor", "judge", "sim_participant", "twin"]}]}
```

`roles` lists roles whose **first** route is this node. `models_missing` is checked for Ollama only.

### `PUT /routing`

```json
{"role": "judge", "routes": ["mac/phi4-mini", "gpubox/gemma3:4b"]}
```

Returns `{"status": "updated", "role": "judge"}`. This replaces the whole list, including fallbacks.
Routes naming unknown nodes are dropped silently. `400` unknown role; a route without `/` currently
gives `500`.

### `POST /byok`

| Field | Required | Notes |
|---|---|---|
| `name` | yes | node name; replaces an existing one |
| `kind` | yes | see [provider kinds](../developer-manual/llm-routing.md#provider-kinds) |
| `url` | for `openai_compat` | otherwise a default |
| `api_key` | no | held in memory only |

Returns `{"status": "added", "node": "openai"}`.

### `POST /telemetry`

Any JSON object; `name` (or `hostname`) identifies the machine. Returns `{"ok": true}`. Fields sent
by `node_monitor.py`:

```json
{"name": "gpubox", "hostname": "…", "os": "Linux …", "cpu_pct": 12.5, "cpu_count": 12,
 "cpu_temp_c": 55.0, "ram_used_mb": 4100, "ram_total_mb": 7800, "swap_used_mb": 0,
 "battery": {"percent": 90, "plugged": true}, "net_up_kbps": 12.0, "net_down_kbps": 40.0,
 "gpus": [{"name": "…", "util_pct": 70, "vram_used_mb": 3200, "vram_total_mb": 4096,
           "temp_c": 66, "power_w": 40}],
 "ollama": {"reachable": true, "models": [{"name": "gemma3:4b", "size_mb": 3300,
            "vram_mb": 3000, "gpu_pct": 91, "context": 4096}]}}
```

### `GET /telemetry`

```json
{"machines": [{"name": "gpubox", "received_at": "…"}],
 "llm": {"type": "llm", "active": [], "recent": [], "totals": []}}
```

See [`llm` messages](websockets.md#llm).

### `GET /experiments`

```json
{"experiments": [{"id": "exp_20a7e173", "name": "pilot", "sessions": 1, "config": {}}]}
```

### `POST /experiments`

Body `{"name": "pilot", "config": {}}`; returns `{"id": "exp_20a7e173", "name": "pilot"}`. In memory
only; `config` does not change behaviour.
