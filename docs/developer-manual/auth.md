---
title: Researcher login
description: Accounts, roles, cookie sessions and how endpoints are guarded
order: 8
---

# Researcher login

The dashboard and every researcher endpoint require a login. Participants need no account; they
join with a code as before.

## Accounts and roles

Accounts live in the `researchers` table (`storage/models.py`). Passwords are stored only as a
`scrypt` hash with a per-password random salt (`storage/auth.py`); the plain password is never
written. Two roles:

- **admin**: everything, including routing, BYOK, deletes and managing accounts.
- **researcher**: view sessions, reports, steering, create sessions; not the admin-only actions.

The first admin is seeded from `ATTACK_AGENT_ADMIN_USERNAME` / `ATTACK_AGENT_ADMIN_PASSWORD` when
the table is empty (set the password in `.env`). Add more with `POST /auth/users` (admin only).

## Login and cookies

`POST /auth/login` checks the password and sets an **httpOnly** cookie (`aa_session`) naming a
row in `auth_sessions` that expires after `ATTACK_AGENT_AUTH_TTL_HOURS`. The browser sends the
cookie automatically, including on the WebSocket feeds, so no token ever appears in a URL. Set
`ATTACK_AGENT_AUTH_COOKIE_SECURE=true` behind HTTPS. `POST /auth/logout` deletes the session;
`GET /auth/me` reports who is signed in.

| Endpoint | Role |
|---|---|
| `/auth/login`, `/auth/logout`, `/auth/me` | anyone |
| `/auth/users` (GET/POST), `/auth/users/{username}` (DELETE) | admin |
| `PUT /routing`, `POST /byok`, `DELETE /sessions/{id}`, `DELETE /participants/{id}`, `POST /telemetry` | admin |
| other researcher endpoints and the dashboard feeds | researcher or admin |

## The legacy admin token

`ATTACK_AGENT_ADMIN_TOKEN` still works for scripts and automation, sent as the `X-Admin-Token`
**header** (it maps to the admin role). It is no longer accepted as a `?admin_token=` query
parameter on HTTP, which kept it out of logs and history. WebSocket clients that cannot set a
cookie may still pass `?admin_token=` as a fallback; the browser dashboard uses the cookie.

## Not yet covered

Participant-facing endpoints (`/sessions/{id}/stream`, `/abort`, `/questionnaire`) still have no
per-session participant secret: anyone with a session ID can act as that participant. Closing that
needs a participant token issued at join time and is tracked on the
[roadmap](roadmap.md#phase-6-researcher-login). A researcher signed in on the same browser as a
participant view would carry the cookie into the participant stream and see profile events; use a
separate browser/device for participants.
