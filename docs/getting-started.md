---
title: Getting started
description: Fresh clone to a first finished session on one machine
order: 1
---

# Getting started

This page takes you from a fresh clone to a finished session on **one machine**. For several
laptops, see [Multi-machine deployment](user-manual/multi-machine.md).

Everything is started through one script in the repository root, `run.sh`. Run
`bash run.sh help` to list its commands; they are all described under
[Command line](api/cli.md#runsh).

## Prerequisites

| Tool | Needed for | Install |
|---|---|---|
| Git | cloning | your package manager |
| [uv](https://docs.astral.sh/uv/) | Python 3.11+ and dependencies | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| [Bun](https://bun.sh) | building the web UI | `curl -fsSL https://bun.sh/install \| bash` |
| [Ollama](https://ollama.com) | running models locally | `bash run.sh install` |

`run.sh` and the scripts it calls are Bash. On Windows, use Git Bash or WSL, or run the underlying
commands shown in [Without the scripts](#without-the-scripts).

## 1. Clone and install a model

```bash
git clone https://github.com/Rahul-aithal/attack-agent.git
cd attack-agent
bash run.sh install    # installs Ollama if missing and pulls llama3.2:3b
```

`install` is for **one machine**: with no `deploy.yaml`, every role (chat, extraction, twin, judge)
uses this single model. It pulls `ATTACK_AGENT_MODEL_NAME` from the shell or `.env`
(default `llama3.2:3b`), so set that first if you want a different model. For separate models on
several laptops, skip `install` and follow [Multi-machine deployment](user-manual/multi-machine.md).

## 2. Check the code works (no model needed)

```bash
uv sync
bash run.sh test
```

The tests use a fake model provider and temporary folders, so they run fully offline.

## 3. Start the web app

```bash
bash run.sh serve
```

This installs dependencies, repairs a broken `.venv`, rebuilds the web UI if its sources changed,
and starts the server on port **8000**. It is safe to run again after every `git pull`. Watch the
terminal for a line like:

```text
admin token: 3qk9…
```

The token changes on every restart. To keep one, copy `.env.example` to `.env` and set
`ATTACK_AGENT_ADMIN_TOKEN`.

## 4. Run your first session

1. Open `http://localhost:8000/?view=researcher`, paste the admin token, and click
   **+ New session**. A 6-character join code appears.
2. In a private window or another device, open `http://localhost:8000/?view=participant`.
3. Tick **both** consent boxes, enter the code and click **Join**.
4. Chat. With default settings the profiling chat lasts between 8 and 30 replies.
5. Reply to the simulated request, answer all 50 questionnaire items and read the debrief.
6. Back on the researcher page, open the report (**Markdown** or **PDF**).

> [!TIP]
> To rehearse quickly, put `ATTACK_AGENT_MIN_TURNS=2` and `ATTACK_AGENT_MAX_TURNS=3` in `.env`
> and restart. Remove them before collecting real data.

## Terminal alternative

```bash
bash run.sh chat
```

This runs one session in the terminal. It shows the live profile, so use it for development, not
with real participants. See [Command line](api/cli.md#attack-agent).

## Without the scripts

```bash
uv sync
(cd web && bun install && bun run build)
uv run attack-agent-serve
```

Run these from the **repository root**: `.env`, `deploy.yaml`, `outputs/` and `web/dist` are all
resolved relative to the current directory.

## Next steps

- Researchers: [Running a session](user-manual/researcher.md)
- Developers: [Development setup](developer-manual/setup.md), then
  [Architecture](developer-manual/index.md) and [Known issues](developer-manual/known-issues.md)
