---
title: Web UI
description: React app structure and development server
order: 7
---

# Web UI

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
| `components/Steering.tsx` | transcript, memory, steering, agent thinking (the planner's live plan) |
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
bash run.sh serve    # terminal 1: API on :8000
bash run.sh web      # terminal 2: Vite, usually on :5173
```

`vite.config.ts` proxies every API path to `:8000`. When you add an endpoint with a new top-level
path, add it to `server.proxy` too.

Reports are fetched by `components/ReportButtons.tsx` with the token in the `X-Admin-Token` header,
then shown in a panel on the same page (no new tab, so pop-up blockers and in-app browsers cannot
stop it) or saved as a file, so a failure shows a message instead of leaving the dashboard.

## Adding an event to the UI

1. Emit it in the engine with `_emit`.
2. If it reveals the profile, add it to `RESEARCHER_ONLY_EVENTS` in `api/manager.py`.
3. Add a field to `SessionState` and a `case` in `useSession.ts`.
4. Render it.
5. Document it in [Events](../api/events.md).

`api.ts` is written by hand; keep it in step with the API.
