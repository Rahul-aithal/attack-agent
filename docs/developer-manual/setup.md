---
title: Development setup
description: Install, test, lint and run for development
order: 1
---

# Development setup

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
| Tests | `bash run.sh test` |
| One test | `bash run.sh test tests/test_router.py -k fallback` |
| Lint | `bash run.sh lint` |
| Type check | `uv run mypy src` |
| API server | `bash run.sh serve` |
| Web dev server | `bash run.sh web` (start the API first) |
| Web production build | `cd web && bun run build` |
| Docs preview | `bash run.sh docs` |
| Docs build (fails on broken links) | `bash run.sh docs build` |

`bash run.sh help` lists every command; see [Command line](../api/cli.md#runsh).

> [!NOTE]
> `ruff` is clean. `mypy src` reports 18 existing errors (checked 30 November 2026), so compare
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

The site is built with [VitePress](https://vitepress.dev). Pages are plain Markdown files under
`docs/`, one folder per sidebar section. Preview with `bash run.sh docs` (needs Bun) and check with
`bash run.sh docs build`, which fails on broken links. `docs/README.md` explains the conventions
and publishing.
