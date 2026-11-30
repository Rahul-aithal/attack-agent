# AGENTS.md

Guidance for AI coding agents working in this repository.

## Project

Defensive, consent-based research prototype (Final Year Project). A chat agent estimates Big Five
traits, a digital twin predicts the reaction to a harmless simulated request, and the prediction is
compared with the real outcome.

## Commands (run from the repository root)

| Task | Command |
|---|---|
| Install | `uv sync` and `(cd web && bun install)` |
| Test (offline, no models) | `uv run pytest` |
| Lint | `uv run ruff check src tests analysis scripts` |
| Type check | `uv run mypy src` (has existing errors; add none) |
| Run the app | `bash scripts/serve.sh` (needs Ollama) |
| Build web UI | `(cd web && bun run build)` |
| Build docs (fails on broken links) | `(cd docs && bun install && bun run build)` |

## Layout

- `src/attack_agent/engine/session_engine.py`: the whole study flow; start here
- `src/attack_agent/engine/`: chat, extraction, profiler, twin, scenario, judge; `llm/` routing
- `src/attack_agent/api/`: FastAPI app and session manager
- `src/attack_agent/storage/`: SQLite and checkpoints
- `web/src/`: React UI; `useSession.ts` turns events into state
- `tests/`: use `tests/fakes.py::FakeProvider`, never a real model

## Rules

- Keep every scenario fictional and harmless. Never weaken consent, the debrief or the scenario
  safety filter, and never request real secrets or real URLs.
- Never commit `outputs/`, `.env`, `deploy.yaml` or database files; they hold research data,
  secrets or private addresses.
- New events that reveal the profile go in `RESEARCHER_ONLY_EVENTS` (`api/manager.py`).
- Settings belong in `config.py`; pass `settings` in rather than calling `get_settings()`.
- There are no database migrations: adding a column breaks existing databases.
- Strategy-map citations are unverified hypotheses; do not present them as fact.
- Update tests and docs with every behaviour change.

## Documentation

Markdown in `docs/src/content/docs/`:

- [Architecture](docs/src/content/docs/developer-manual/index.md)
- [Session engine](docs/src/content/docs/developer-manual/session-engine.md)
- [HTTP API](docs/src/content/docs/api/rest.md), [WebSockets](docs/src/content/docs/api/websockets.md),
  [events](docs/src/content/docs/api/events.md)
- [Configuration](docs/src/content/docs/reference/configuration.md)
- [Known issues](docs/src/content/docs/developer-manual/known-issues.md): read before changing code
