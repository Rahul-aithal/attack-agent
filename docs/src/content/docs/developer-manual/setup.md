---
title: Development setup
description: Install, test, lint and run for development
sidebar:
  order: 1
---

## Install

```bash
git clone https://github.com/Rahul-aithal/attack-agent.git && cd attack-agent
uv sync                         # includes the dev group
uv sync --extra analysis        # optional: matplotlib
(cd web && bun install)
cp .env.example .env
```

## Daily commands

| Task | Command |
|---|---|
| Tests | `uv run pytest` |
| One test | `uv run pytest tests/test_router.py -k fallback` |
| Lint | `uv run ruff check src tests analysis scripts` |
| Type check | `uv run mypy src` |
| API server | `bash scripts/serve.sh` |
| Web dev server | `bash scripts/run_web_dev.sh` (start the API first) |
| Web production build | `cd web && bun run build` |

> [!NOTE]
> `ruff` is clean. `mypy src` reports 18 existing errors (checked 26 November 2026), so compare
> against that baseline and do not add more.

The server does not reload on code changes. For auto-reload:

```bash
uv run uvicorn attack_agent.api.app:app --reload --port 8000
```

## Working without models

Tests inject `tests/fakes.py::FakeProvider`:

```python
from attack_agent.engine.llm import Route, Router, ROLES
from tests.fakes import FakeProvider

router = Router({"fake": FakeProvider("fake")},
                {role: [Route("fake", "m")] for role in ROLES}, settings)
```

## Conventions

- Python 3.11+, line length 100, ruff rules `E F I UP B`.
- `.gitattributes` forces LF line endings.
- Never commit `outputs/`, `.env`, `deploy.yaml` or `*.db`.
- Add or update a test with each behaviour change.
- Update these docs in the same change.

## Editing the docs

The site is built with Astro Starlight. Pages are Markdown under `docs/src/content/docs/`. See `docs/README.md` for preview and publishing.
