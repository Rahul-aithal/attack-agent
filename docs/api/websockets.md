---
title: WebSockets
description: Session stream and researcher feed protocols
order: 2
---

# WebSockets

All frames are JSON text. Use `wss://` if you put the server behind TLS.

## Session stream

```text
ws://<server>:8000/sessions/{id}/stream                       participant
ws://<server>:8000/sessions/{id}/stream?device=mobile         participant on a phone
ws://<server>:8000/sessions/{id}/stream?admin_token=<token>   researcher
```

| | Participant (no valid token) | Researcher |
|---|---|---|
| Starts the session | yes | no |
| Researcher-only events | withheld | received |
| Connections | one; newest wins | any number |
| Disconnect | starts the grace timer | no effect |

On connect the server sends the full event history, then live events. A session known only from its
checkpoint is restored first. The server closes the socket after a finished session is saved. An
unknown ID receives `{"type":"error","message":"session not found"}`.

### Client messages

The field `type` is accepted in place of `kind`.

| `kind` | Fields | Allowed from |
|---|---|---|
| `message` | `text` (cut at 2000 characters) | both |
| `questionnaire` | `responses`: `{"1": 4, …}` | both |
| `abort` | none | both |
| `client_info` | `device`: `mobile` or `desktop` | participant |
| `questionnaire_progress` | `answered`: integer | participant |
| `steer` | `focus`: trait list or null, `note`: string or null | researcher |
| `finish_profiling` | none | researcher |

```json
{"kind": "steer", "focus": ["openness"], "note": null}
```

Send `message` after `await_message` and `questionnaire` after `await_questionnaire`.

If a newer participant connection replaces yours, you receive `{"type":"replaced"}` and the socket
closes. Do not reconnect.

## Researcher feed

```text
ws://<server>:8000/admin/stream?admin_token=<token>
```

On connect: `sessions`, `machines`, `llm`; `nodes` follows and is re-sent when health changes
(checked every 5 s). The client sends nothing. A bad token receives
`{"type":"error","message":"admin token required"}` and is closed.

| `type` | Payload |
|---|---|
| `sessions` | `sessions`: as in [`GET /sessions`](rest.md#get-sessions) |
| `nodes` | `nodes`: as in [`GET /nodes`](rest.md#get-nodes) |
| `machines` | `machines`: latest report per machine plus `received_at` |
| `llm` | see below |

### `llm`

| Field | Contents |
|---|---|
| `active` | running calls: `call_id`, `role`, `node`, `model`, `kind`, `session_id`, `join_code`, `started_at`, `running_ms` |
| `recent` | last 40 calls, adding `latency_ms`, `ok`, `parse_ok`, `error`, `created_at` |
| `totals` | per role, node and model: `calls`, `failed`, `total_ms`, `last_ms`, `avg_ms` |
