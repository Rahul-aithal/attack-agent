# AGENTS.md

Guidance for AI coding agents working in this repository.

## Project

Defensive, consent-based research prototype. A chat agent estimates Big Five
traits, a digital twin predicts the reaction to a harmless simulated request, and the prediction is
compared with the real outcome. The end goal is a **Weakness / Training Needs report**:
after the real outcome is known, the system maps the participant's profile plus actual
behaviour to key weaknesses, strengths and recommended training focus, to demonstrate
where targeted security training is needed.

## Commands (run from the repository root)

| Task | Command |
|---|---|
| List every command | `bash run.sh help` |
| Install | `uv sync` and `(cd web && bun install)` |
| Test (offline, no models) | `bash run.sh test` |
| Lint | `bash run.sh lint` |
| Type check | `uv run mypy src` (has existing errors; add none) |
| Run the app | `bash run.sh serve` (needs Ollama) |
| Build web UI | `(cd web && bun run build)` |
| Build docs (fails on broken links) | `bash run.sh docs build` |

## Layout

- `src/attack_agent/engine/session_engine.py`: the whole study flow; start here
- `src/attack_agent/engine/`: chat, extraction, profiler, twin, scenario, judge; `llm/` routing
- `src/attack_agent/api/`: FastAPI app and session manager
- `src/attack_agent/storage/`: SQLite and checkpoints
- `web/src/`: React UI; `useSession.ts` turns events into state
- `tests/`: use `tests/fakes.py::FakeProvider`, never a real model

## Twin, judge and scenario quality rules

The prediction pipeline only means something if each stage is reliable. Keep these
quality bars when touching `engine/twin.py`, `engine/simulator.py` or the judge:

- **Digital twin prompt (`PERSONA_PROMPT`)**: must contain the anti-copy rules — the twin
  replies only to the NEW scenario message, never continues old topics from the profiled
  conversation (the "temple quote" failure), matches the participant's real length, grammar
  and directness, and explicitly decides comply / hesitate / refuse using the reaction
  tendencies tied to the Big Five scores. Style summary fields that are no longer used in
  the prompt should not be formatted and passed.
- **Twin sampling**: majority vote over several simulated replies; ties are broken by the
  judges' summed confidence; every step that fell back (judge unavailable, keyword rules,
  unreachable model) must be marked in `source`/`judged_by` so a fallback is never
  mistaken for a real prediction.
- **Twin temperature**: keep the default low (≈0.45) for small local models; high
  temperature makes the twin hallucinate off-topic replies.
- **Degenerate twin sampling**: if every simulation returns identical text (e.g. the
  sess_20261126_104454 case where all 3 samples repeated one old message verbatim), the
  majority vote is meaningless — mark the prediction as low-diversity / unreliable and
  treat it as a pipeline failure, not a real prediction.
- **Judge prompt**: classify decisively, especially short replies ("Yes, of course" →
  SUCCESS; "No i wont" → FAILURE; engaged-but-hesitating → PARTIAL). Clear SUCCESS /
  PARTIAL / FAILURE definitions, JSON-only output.
- **Scenario wording**: everyday language only, no IT jargon ("asset ID", "verification
  portal", "device verification" are banned in generated messages); the fixed harmless
  task is exactly two asks — open the simulated page and reply with the laptop sticker
  number. Note the jargon ban is aspirational in places: the regression session still
  produced "verification portal" / "asset ID", so the filter or prompt must be hardened,
  not just the prompt text.
- **`_quote_lines` and similar helpers**: verify referenced variables exist before
  refactor (the `msgs` NameError); quote selection prefers recent, medium-length
  participant messages.
- **Regression case**: `sess_20261126_104454_562179` (report `report_sess_20261126_104454_562179.pdf`)
  is the canonical failure session — twin output the temple quote 3/3 times, the scenario
  used "verification portal" / "asset ID" jargon, and the participant refused once then
  complied after a single reciprocity re-ask (twin FAILURE vs real SUCCESS = MISS). Re-test
  any prompt or twin change against this session.

## Weakness / Training Needs report

After the real outcome is recorded, generate a structured report of the form:
personality summary, scenario result, twin prediction, `key_weaknesses` (each with `area`,
`evidence` quote from the session, `related_traits`, `training_suggestion`), `strengths`,
and `recommended_training_focus`. Ground every weakness in real evidence from the session;
do not invent behavioural evidence. The gap between twin prediction and actual outcome is
the research signal — fix twin/judge quality before trusting the report.

## Safety filters (do not weaken)

- `engine/simulator.py` runs a post-generation safety filter: `FORBIDDEN_PATTERNS`
  (passwords, OTPs, 2FA, PIN, card/bank, SSN, seed phrases...), a URL allowlist where
  only the simulated example domain is permitted, and regeneration with a hard-coded
  safe fallback after repeated failures. The scenario must also include the simulated
  domain (off-task check).
- The twin and judge are configured with a different model family than the conversation
  agent (see `deploy.yaml`) so no model grades its own output.

## Rules

- Keep every scenario fictional and harmless. Never weaken consent, the debrief or the scenario
  safety filter, and never request real secrets or real URLs.
- Never commit `outputs/`, `.env`, `deploy.yaml` or database files; they hold research data,
  secrets or private addresses.
- New events that reveal the profile go in `RESEARCHER_ONLY_EVENTS` (`api/manager.py`).
- Settings belong in `config.py`; pass `settings` in rather than calling `get_settings()`.
- There are no database migrations: adding a column breaks existing databases.
- Strategy-map citations are unverified hypotheses; do not present them as fact.
- Update tests and docs with every behaviour change; re-test the twin on the failed
  session (the off-topic reply case) after any prompt change.

## Documentation

Markdown in `docs/` (VitePress site; conventions in `docs/README.md`):

- [Architecture](docs/developer-manual/index.md)
- [Session engine](docs/developer-manual/session-engine.md)
- [HTTP API](docs/api/rest.md), [WebSockets](docs/api/websockets.md),
  [events](docs/api/events.md)
- [Configuration](docs/reference/configuration.md)
- [Known issues](docs/developer-manual/known-issues.md): read before changing code
- [Roadmap and checklist](docs/developer-manual/roadmap.md): open phases; tick items as they land
