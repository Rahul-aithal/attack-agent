---
title: Testing
description: Test suite layout and how to write tests
order: 9
---

# Testing

```bash
bash run.sh test                 # same as uv run pytest
bash run.sh test -k questionnaire
```

77 tests passed offline on 30 November 2026. `asyncio_mode = "auto"` is set in `pyproject.toml`.

| File | Covers |
|---|---|
| `test_schemas.py` | model validation |
| `test_profiler.py` | profiler and stop rule |
| `test_router.py` | health checks, fallback, call records |
| `test_io.py` | prediction parsing and output files |
| `test_pipeline_mock.py` | extraction and a full flow |
| `test_engine_extras.py` | safety filter, questionnaire, engine flow, steering, memory, resume, twin |
| `test_api.py` | endpoints, WebSockets, rejoin, history, reports, telemetry |

## Writing tests

- Use `FakeProvider`; it answers according to the prompt text. If you reword a prompt, check that the
  fake still recognises it.
- Isolate files: set `ATTACK_AGENT_OUTPUT_DIR` and `ATTACK_AGENT_DATABASE_URL` under `tmp_path`,
  then call `get_settings.cache_clear()`.
- Set small `min_turns` and `max_turns` for full-session tests.
- `FakeProvider(healthy=False)` and `fail=True` simulate outages.

There are no automated web UI tests; `bun run build` type-checks it.
