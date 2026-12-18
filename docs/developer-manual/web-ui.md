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
| `src/pacing.ts` | participant chat pacing: typing delay and 2–3 bubbles per long reply |
| `components/Participant.tsx` | consent, chat, questionnaire, debrief |
| `components/Researcher.tsx` | home dashboard and live session screen |
| `components/SessionView.tsx` | phase stepper and profiling progress |
| `components/Steering.tsx` | transcript, memory, steering, agent thinking (the planner's live plan), consistency flags |
| `components/Training.tsx` | Weakness / Training Needs report panel |
| `components/Monitor.tsx` | machines and model activity |
| `components/History.tsx` | previous sessions |
| `components/charts.tsx` | radar and convergence charts |
| `components/ui.tsx` | panel, button, input, badge |

URL parameters: `view=participant|researcher`, `code=<join code>`, `session=<id>`.

## Participant chat pacing

The participant page never shows raw tokens (`agent_token` is researcher only). Instead
`usePacedChat` (`src/pacing.ts`) shows a typing indicator and reveals each message after a delay
based on its length (20 ms per character, 0.6–2.4 s, minus the time already spent waiting for
the model, at least 0.25 s). A message longer than about 110 characters is split at sentence ends
into 2–3 bubbles, each "typed" in turn; a web address is never split. The simulated request is
always one bubble, so every participant sees the same stimulus. The send button stays disabled
until the last bubble is shown. History replayed after a reconnect arrives within 0.8 s and is
shown at once. This is presentation only: the server stores each message whole. Tests:
`web/tests/pacing.test.ts` (`cd web && bun test`).

The participant view is titled **Chat study** (tab and header); "Attack Agent" and
"susceptibility" appear only in the researcher view, so the page does not tell participants what
is being measured. The debrief explains the study afterwards.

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
