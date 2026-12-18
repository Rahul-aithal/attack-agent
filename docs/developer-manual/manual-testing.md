---
title: Manual testing checklist
description: What the automated tests cover, and what you still need to check by hand
order: 10
---

# Manual testing checklist

The automated suites (`bash run.sh test`, `cd web && bun test`) run offline with a fake model and a
fake browser. They prove the wiring, not the experience. This page lists what they cover and what
you should check by hand before relying on a build, especially the parts that need **real models**,
a **real browser/phone**, or a **real deployment**.

## Covered by automated tests

- [x] Session flow end to end on a fake model: profiling → twin → scenario → questionnaire → debrief.
- [x] Twin sampling, degenerate/fallback marking, judge fallback to keyword rules.
- [x] Scenario safety filter and quality gate (jargon, study-leak, wrong URL); the lead-in gate.
- [x] Consistency flags grounded in the chat; the researcher-only filter never leaks to participants.
- [x] Training report fields and that every quote exists in the session.
- [x] Share replies / question trimming; chat bubble splitting and typing delay (`bun test`).
- [x] Real-link target selection, allow-list, visit recording, `refused_but_opened` flag, endpoint.
- [x] Researcher login: password hashing, cookie sessions, roles, endpoint gating, query-token rejected.

Run them, plus `bash run.sh lint`, `uv run mypy src` (18 known errors, add none),
`(cd web && bun run build)` and `bash run.sh docs build`, before every commit.

## Needs a real model (Ollama / the multi-laptop setup)

The fake model always returns well-formed answers, so quality only shows up live.

- [ ] **Twin does not copy the old chat** on your real twin model. Acceptance: 3 live runs with no
  `degenerate` prediction. On 18 Dec `gemma3:4b`/`llama3.2:3b` still copied sometimes.
- [ ] **Scenario and lead-in read naturally** and stay on-task (no jargon, no study mentions, the
  link present). Re-check the regression session once its data is local.
- [ ] **Contradiction check**: how many real contradictions it catches on the routed planner model
  (small models missed some; the verify step keeps false flags out).
- [ ] **Planner** routed to a 4B+ model (3B lumped unrelated topics under one label).
- [ ] **Embeddings**: `ollama pull nomic-embed-text`, then `bash run.sh check`; tune
  `semantic_repeat_threshold`.
- [ ] **Judge accuracy** against a few hand-labelled replies before trusting match rates.

## Needs a real browser / phone

Nothing in the UI is browser-tested beyond type-checking and the pure pacing logic.

- [ ] Participant chat on a **phone**: bubble splitting, typing indicator, the warm-up and the ask,
  the questionnaire, reconnect after sleep/refresh.
- [ ] Researcher dashboard: **sign in / sign out**, the live feed, steering, the Agent-thinking,
  Consistency-flags and Weakness/training panels, reports.
- [ ] A **researcher** (not admin) account sees no routing/BYOK controls and gets a clear message.
- [ ] The participant tab is titled **Chat study** (not "Attack Agent · susceptibility").

## Needs a real deployment

- [ ] **Login over HTTPS** with `ATTACK_AGENT_AUTH_COOKIE_SECURE=true`; the cookie is set, survives
  a reload, and the WebSocket feeds authenticate from it (no token in any URL).
- [ ] The opt-in **real link**: point your study domain at the server, confirm `/v/<token>` records
  the visit and the dashboard/report show it; confirm the landing page shows nothing to fill in.
- [ ] Set a stable `ATTACK_AGENT_ADMIN_PASSWORD` in `.env`; confirm the first admin is seeded once.

## Before running real participants (ethics / safety)

- [ ] Ethics/IRB approval covers the chat, the simulated request, and — if used — the **real link**
  and its **IP/user-agent logging**.
- [ ] Consent screen and debrief match what the study actually does (they switch wording when the
  real link is on).
- [ ] No leftover `outputs/twin_prediction.txt` (it overrides the twin in every session).
- [ ] Do not expose the server to the internet without a reverse proxy and HTTPS; `/v/<token>` and
  join codes are unauthenticated and unthrottled.
