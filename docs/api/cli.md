---
title: Command line
description: Executables, flags and scripts
order: 4
---

# Command line

Run everything from the repository root: settings, `deploy.yaml`, `outputs/` and `web/dist` are
found relative to the current directory.

## `run.sh`

`run.sh` is the single entry point. `bash run.sh help` (or no command at all) prints the list below.
Each command hands over to a script or executable described further down, so you can also call
those directly.

| Command | What it does | Runs |
|---|---|---|
| `chat` | one session in the terminal | `scripts/run_agent.sh` → [`attack-agent`](#attack-agent) |
| `serve` | API and web UI on :8000; prints the admin token | `scripts/serve.sh` → [`attack-agent-serve`](#attack-agent-serve) |
| `web` | web UI development server (start `serve` first) | `scripts/run_web_dev.sh` |
| `install [node]` | install Ollama and pull this machine's models: those of its `deploy.yaml` node (found by IP address, or named), else `ATTACK_AGENT_MODEL_NAME` (default `llama3.2:3b`) | `scripts/install_ollama.sh` |
| `check` | ask every routed model for a reply; exit status 1 if any is not running | `scripts/check_llms.sh` |
| `node <model>...` | model machine without `deploy.yaml`: expose Ollama on the network and pull the listed models | `scripts/node_ollama.sh` |
| `monitor --server <url> --token <token> --name <name>` | report this machine's stats to the dashboard | `scripts/node_monitor.py`, [options](../user-manual/multi-machine.md#monitoring) |
| `eval [options]` | synthetic-persona sessions | [`attack-agent-eval`](#attack-agent-eval) |
| `analysis <report> [args]` | `accuracy`, `calibration`, `twin_match` or `ablations` | [`analysis/`](#analysis) |
| `test [pytest args]` | run the tests | `pytest` |
| `lint` | check code style | `ruff check src tests analysis scripts` |
| `docs [dev\|build\|preview]` | documentation site; `dev` by default | `scripts/docs.sh` |

`chat`, `serve`, `web`, `check` and `lint` take no arguments; change their behaviour in `.env`
(see [Configuration](../reference/configuration.md)). A wrong command or argument prints a short
error and exits with status 2.

```bash
bash run.sh test tests/test_router.py -k fallback    # extra arguments go to pytest
bash run.sh eval --persona p_skeptic --repeats 3
bash run.sh analysis ablations --key extractor_mode
```

## Executables

### `attack-agent`

`uv run attack-agent` (or `bash run.sh chat`) runs one session in the terminal and saves it. It prints the consent notice and
continuing counts as consent, so show it to the participant.

| Input | Effect |
|---|---|
| `/quit`, `quit`, `exit`, Ctrl+C or Ctrl+D | abort |
| `/status` | show the profile (profiling chat only; hangs during the scenario) |
| Enter at a questionnaire item | skip it |

The terminal shows the profile and prediction, so use the web UI for real participants.

### `attack-agent-serve`

`uv run attack-agent-serve` (or `bash run.sh serve`) starts the API and web UI. Configure it with `ATTACK_AGENT_API_HOST`
and `ATTACK_AGENT_API_PORT`.

### `attack-agent-eval`

`uv run attack-agent-eval` (or `bash run.sh eval`) plays full sessions with synthetic personas.

| Flag | Default | Meaning |
|---|---|---|
| `--persona ID` | all | run one persona |
| `--personas` | `all` | accepted but has no effect |
| `--repeats N` | 1 | repetitions |
| `--experiment TAG` | none | stored as `experiment_id` |
| `--selection-mode MODE` | setting | strategy selection |
| `--profiler beta\|v1` | setting | profiler |
| `--extractor llm\|keyword` | setting | extractor |
| `--no-stopping-rule` | off | run to `max_turns` |

## Analysis

`bash run.sh analysis <report>`, which runs
`uv run --extra analysis python -m analysis.<accuracy|calibration|twin_match|ablations>`.
`ablations` takes `--key`. See [Experiments and analysis](../user-manual/experiments.md#analysis-scripts).

## Scripts

These are what `run.sh` calls.

| Script | Purpose |
|---|---|
| `scripts/serve.sh` | prepare the environment, build the UI if stale, start the server |
| `scripts/run_agent.sh` | prepare (as `serve.sh` does), then run the terminal client `attack-agent` |
| `scripts/_prepare.sh` | shared setup, sourced by the two above |
| `scripts/run_web_dev.sh` | Vite development server |
| `scripts/install_ollama.sh [NODE]` | install and start Ollama, pull this machine's models |
| `scripts/check_llms.sh` | one request to each routed `node/model`, without fallback |
| `scripts/_models.sh` | shared by the two above: reads `deploy.yaml` (routes as `node/model`) or `.env` |
| `scripts/node_ollama.sh MODEL…` | bind Ollama to the network and pull models |
| `scripts/node_monitor.py` | report machine stats; [options](../user-manual/multi-machine.md#monitoring) |
| `scripts/docs.sh [dev\|build\|preview]` | install the docs' dependencies and run VitePress |
