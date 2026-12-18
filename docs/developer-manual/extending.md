---
title: Common changes
description: Recipes for settings, endpoints, personas and prompts
order: 13
---

# Common changes

## Add a setting

1. Add a typed field with a default to `Settings` in `config.py`.
2. Read it through the injected `settings`, not `get_settings()`, so tests and sweeps can override
   it.
3. Add it to `.env.example` if users will change it.
4. If it affects results, add it to `SessionManager._settings_snapshot` and the snapshot in
   `evaluation/run.py`.
5. Update [Configuration](../reference/configuration.md).

## Add an HTTP endpoint

1. Add a route inside `create_app()` in `api/app.py`, **above** the static-files mount.
2. Protect researcher data with `dependencies=[Depends(require_admin)]`.
3. Declare fixed paths before parameterised ones (`/sessions/history` before
   `/sessions/{session_id}`).
4. Add a client function in `web/src/api.ts` and a Vite proxy entry.
5. Add a test in `tests/test_api.py` and document it.

## Add a persona

Append a `Persona` to `evaluation/personas.py` with five 0–1 scores. It appears in `--persona`
automatically.

## Tune the conversation

Edit `REPLY_SYSTEM_PROMPT`, `OPENING_PROMPT`, `TRAIT_ANGLES` or `TRAIT_TOPIC_HINTS`. Run the tests:
some assert on prompt wording. If participants will see something new, update the consent text in
both `Participant.tsx` and `cli/chat.py`, and check your ethics approval.

## Add a column or table

Read [Schema changes](storage.md#schema-changes) first.
