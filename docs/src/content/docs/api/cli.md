---
title: Command line
description: Executables, flags and scripts
sidebar:
  order: 4
---

Run from the repository root.

## Executables

### `attack-agent`

`uv run attack-agent` runs one session in the terminal and saves it. It prints the consent notice and
continuing counts as consent, so show it to the participant.

| Input | Effect |
|---|---|
| `/quit`, `quit`, `exit`, Ctrl+C or Ctrl+D | abort |
| `/status` | show the profile (profiling chat only; hangs during the scenario) |
| Enter at a questionnaire item | skip it |

The terminal shows the profile and prediction, so use the web UI for real participants.

### `attack-agent-serve`

`uv run attack-agent-serve` starts the API and web UI. Configure it with `ATTACK_AGENT_API_HOST`
and `ATTACK_AGENT_API_PORT`.

### `attack-agent-eval`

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

`uv run python -m analysis.<accuracy|calibration|twin_match|ablations>`; `ablations` takes `--key`.

## Scripts

| Script | Purpose |
|---|---|
| `scripts/serve.sh` | prepare the environment, build the UI if stale, start the server |
| `scripts/run_agent.sh` | prepare, then run the terminal client |
| `scripts/_prepare.sh` | shared setup, sourced by the two above |
| `scripts/run_web_dev.sh` | Vite development server |
| `scripts/install_ollama.sh` | install Ollama and pull `llama3.2:3b` |
| `scripts/node_ollama.sh MODEL…` | bind Ollama to the network and pull models |
| `scripts/node_monitor.py` | report machine stats; [options](../user-manual/multi-machine.md#monitoring) |
