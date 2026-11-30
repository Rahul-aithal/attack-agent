---
title: Web UI
description: React app structure and development server
sidebar:
  order: 7
---

A single-page React app in `web/`, served in production by FastAPI from `web/dist`.

| File | Responsibility |
|---|---|
| `src/App.tsx` | chooses the view (`?view=`); keeps both mounted so sockets survive switching |
| `src/api.ts` | HTTP calls and the reconnecting WebSocket classes |
| `src/useSession.ts` | reduces session events into `SessionState` |
| `src/types.ts` | shared types |
| `components/Participant.tsx` | consent, chat, questionnaire, debrief |
| `components/Researcher.tsx` | home dashboard and live session screen |
| `components/SessionView.tsx` | phase stepper and profiling progress |
| `components/Steering.tsx` | transcript, memory, steering |
| `components/Monitor.tsx` | machines and model activity |
| `components/History.tsx` | previous sessions |
| `components/charts.tsx` | radar and convergence charts |
| `components/ui.tsx` | panel, button, input, badge |

URL parameters: `view=participant|researcher`, `code=<join code>`, `session=<id>`.

## Reconnection

Sockets reconnect with exponential backoff up to 10 s. On every open the state is reset, because the
server replays the whole session.

## Development server

```bash
bash scripts/serve.sh          # terminal 1: API on :8000
bash scripts/run_web_dev.sh    # terminal 2: Vite, usually on :5173
```

> [!WARNING]
> The proxy in `vite.config.ts` does not list `/join`, `/admin`, `/report` or `/telemetry`, so join
> codes, the live dashboard feed and study reports do not work through the dev server. Either test on
> `:8000` after `bun run build`, or add these entries to `server.proxy`:
>
> ```ts
> "/join": "http://localhost:8000",
> "/admin": { target: "http://localhost:8000", ws: true },
> "/report": "http://localhost:8000",
> "/telemetry": "http://localhost:8000",
> ```

## Adding an event to the UI

1. Emit it in the engine with `_emit`.
2. If it reveals the profile, add it to `RESEARCHER_ONLY_EVENTS` in `api/manager.py`.
3. Add a field to `SessionState` and a `case` in `useSession.ts`.
4. Render it.
5. Document it in [Events](../api/events.md).

`api.ts` is written by hand; keep it in step with the API.
