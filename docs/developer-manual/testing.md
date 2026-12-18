---
title: Testing
description: Test suite layout and how to write tests
order: 9
---

# Testing

```bash
bash run.sh test                 # same as uv run pytest
bash run.sh test -k questionnaire
(cd web && bun test)             # web UI logic (chat pacing)
```

159 Python tests and 5 web tests passed offline on 18 December 2026. `asyncio_mode = "auto"` is set in `pyproject.toml`.

| File | Covers |
|---|---|
| `test_schemas.py` | model validation |
| `test_profiler.py` | profiler and stop rule |
| `test_router.py` | health checks, fallback, call records |
| `test_io.py` | prediction parsing and output files |
| `test_pipeline_mock.py` | extraction and a full flow |
| `test_engine_extras.py` | safety filter, questionnaire, engine flow, steering, memory, resume, twin |
| `test_api.py` | endpoints, WebSockets, rejoin, history, reports, telemetry |
| `test_consistency.py` | consistency flags, contradiction check, researcher-only filter |
| `test_training.py` | Weakness / Training Needs report, quotes grounded in the session |
| `test_natural_chat.py` | share replies (no question) and trimming |
| `test_lead_in.py` | scenario warm-up before the ask: quality gate, agent-only, not judged |
| `web/tests/pacing.test.ts` | participant bubbles and typing delay (`bun test`) |

## Writing tests

- Use `FakeProvider`; it answers according to the prompt text. If you reword a prompt, check that the
  fake still recognises it.
- Isolate files: set `ATTACK_AGENT_OUTPUT_DIR` and `ATTACK_AGENT_DATABASE_URL` under `tmp_path`,
  then call `get_settings.cache_clear()`.
- Set small `min_turns` and `max_turns` for full-session tests.
- `FakeProvider(healthy=False)` and `fail=True` simulate outages.

Web tests cover plain logic only (no browser); `bun run build` type-checks the rest of the UI.
