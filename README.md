# Attack Agent: Conversational Profiling & Controlled Susceptibility Simulation

Academic research prototype. An autonomous conversational agent profiles a
**consenting** participant's **Big Five** personality traits through natural chat (a ReAct loop:
observe → reason → act), hands the profile to a **digital twin** that predicts how the participant
would react to a **harmless simulated social-engineering scenario**, then compares the twin's
prediction with the real outcome. A self-report questionnaire taken afterwards provides ground
truth for measuring profiling accuracy.

> Defensive framing. Every scenario is fictional and harmless: the only task ever asked is to
> "open a simulated page and reply with the number on the sticker on the bottom of your laptop"
> (its asset ID). **No** passwords, OTPs, payment details, or real links are ever involved; a
> safety filter rejects and regenerates any message that tries. Every session has a consent step
> and a debrief; data stays on the study's own machines unless you choose a cloud
> model or database.

**Full documentation** (getting started, user manual, developer manual, API reference) is in
[`docs/`](docs/getting-started.md) and builds as a VitePress site with `bash run.sh docs`: see
[`docs/README.md`](docs/README.md).

---

## What's in the box

| Layer | Where | Notes |
|---|---|---|
| Provider/routing layer | `engine/llm/` | Ollama, OpenAI-compatible, Anthropic, Gemini adapters; role→node→model routing with health-checked fallback |
| Beta-posterior profiler | `engine/profiler.py` | confidence rises with evidence, **falls** when evidence contradicts |
| Signal extractor | `engine/signal_extractor.py` | LLM + symmetric keyword fallback |
| Digital twin + judge | `engine/twin.py` | persona model predicts; a different-family judge classifies |
| Strategy map | `config_data/strategy_map.yaml` | trait→principle table with citations; modes: `literature_map`, `twin_driven`, `random`, `fixed:<p>` |
| Scenario simulator | `engine/simulator.py` | multi-exchange, post-generation safety filter |
| Session engine | `engine/session_engine.py` | async, event-emitting; CONSENT→PROFILING→TWIN→SIMULATION→EVALUATION→QUESTIONNAIRE→DEBRIEF |
| IPIP-50 questionnaire | `data/ipip50.py`, `engine/questionnaire.py` | public-domain Big Five markers, scored |
| Storage | `storage/` | SQLModel/SQLite; JSON+CSV export; delete-my-data |
| HTTP/WebSocket API | `api/` | FastAPI; participant + researcher endpoints; BYOK |
| Web UI | `web/` | Vite + React + TS + Tailwind + Recharts |
| Evaluation | `evaluation/` | synthetic personas with known traits |
| Analysis | `analysis/` | accuracy, calibration, twin-match, ablation tables from SQLite |

CLI, API, and the evaluation runner are all thin clients of the same `SessionEngine`.

---

## Quick start (single machine)

Everything runs through one script, `run.sh` (see [Commands](#commands)).

```bash
# 1. Model backend
bash run.sh install                     # installs Ollama + pulls ATTACK_AGENT_MODEL_NAME (llama3.2:3b)

# 2a. Developer CLI (one session in the terminal)
bash run.sh chat

# 2b. OR the full web app (participant + researcher dashboard)
bash run.sh serve                       # builds web/, starts API on :8000, prints an admin token
# open http://localhost:8000
```

With no `deploy.yaml`, every role uses the single local Ollama (`ATTACK_AGENT_OLLAMA_HOST`,
`ATTACK_AGENT_MODEL_NAME`). Copy `.env.example` to `.env` to change defaults.

---

## Commands

Run from the repo root as `bash run.sh <command>` (or `./run.sh <command>`). With no command it
prints the help.

| Command | What it does | Runs |
|---|---|---|
| `chat` | One session in the terminal | `scripts/run_agent.sh` |
| `serve` | API + web UI on :8000, prints the admin token | `scripts/serve.sh` |
| `web` | Web UI dev server (start `serve` first) | `scripts/run_web_dev.sh` |
| `install [node]` | Install Ollama and pull this machine's models: its `deploy.yaml` node's, else `ATTACK_AGENT_MODEL_NAME` (default `llama3.2:3b`) | `scripts/install_ollama.sh` |
| `node <model>...` | Model machine without `deploy.yaml`: expose Ollama on the network and pull the listed models | `scripts/node_ollama.sh` |
| `check` | Ask every routed model for a reply; stops with exit status 1 if any is not running | `scripts/check_llms.sh` |
| `monitor --server <url> --token <token> --name <name>` | Report machine stats to the dashboard | `scripts/node_monitor.py` |
| `eval [options]` | Synthetic-persona sessions | `attack-agent-eval` |
| `analysis <report> [args]` | `accuracy`, `calibration`, `twin_match` or `ablations` | `analysis/` |
| `test [pytest args]` | Run the tests | `pytest` |
| `lint` | Check code style | `ruff` |
| `docs [dev\|build\|preview]` | Documentation site (preview on :4321) | `scripts/docs.sh` |

`chat`, `serve`, `web` and `check` take no arguments; change their settings in `.env`.
`run.sh` needs Bash, so on Windows use Git Bash or WSL, or run the underlying command directly.

---

## Running across three laptops

The server, web UI and SQLite are light, so they run on the machine **without** a discrete GPU;
the GPU laptops run the models. Each role uses a different model family.

| Machine | Runs | Models |
|---|---|---|
| Windows, 16 GB + RTX 3050 4 GB | agent + extractor | `qwen3:8b` (Qwen) |
| Linux, 8 GB + RTX 2050 4 GB | twin + sim_participant + backup | `gemma3:4b` (Gemma), `llama3.2:3b` |
| MacBook M3, 8 GB | **server + web UI + SQLite** + judge | `phi4-mini` (Phi) |

On each **model machine**, install Ollama, pull its models, and make it reachable on the network
(`OLLAMA_HOST=0.0.0.0`):

- **Linux:** `sudo systemctl edit ollama` → add `[Service]` / `Environment="OLLAMA_HOST=0.0.0.0"`,
  then `sudo systemctl restart ollama` (or run `bash run.sh node <models>`).
- **Windows:** `setx OLLAMA_HOST 0.0.0.0`, quit Ollama from the tray and restart it; allow the port
  (admin PowerShell): `New-NetFirewallRule -DisplayName Ollama -Direction Inbound -Protocol TCP
  -LocalPort 11434 -Action Allow`; set the Wi-Fi network profile to **Private**.

A model machine that has the repository and a copy of `deploy.yaml` can pull its models with
`bash run.sh install` (it finds its node by IP address) or `bash run.sh install <node>`.

Check from the server machine: `curl http://<node-ip>:11434/api/tags`.

On the **server machine** (MacBook):

```bash
uv sync && (cd web && bun install && bun run build)
cp .env.example .env
cp deploy.example.yaml deploy.yaml           # set the node IPs
bash run.sh install mac                      # pulls this node's models (phi4-mini)
bash run.sh serve                            # prints the admin token
```

**Updating:** `git pull` then `bash run.sh serve`. That's all: it syncs
dependencies, repairs a broken `.venv` by itself, always runs the code in `src/`, and rebuilds the
web UI when it changed. (On macOS, keep the repo outside an iCloud-synced `Documents`/`Desktop`
folder; iCloud can flag or offload files inside `.venv`.)

Session data is stored in `outputs/attack_agent.db` on the server machine; copy it off after each
session day. To save to Neon (hosted Postgres) instead, see
[Using Neon](docs/developer-manual/storage.md#using-neon). Set a fixed `ATTACK_AGENT_ADMIN_TOKEN` in `.env` so the token survives restarts.

### Running a session

1. Researcher opens `http://<server-ip>:8000/?view=researcher`, enters the admin token and clicks
   **New session for a participant**. This shows a 6-character **join code** and a link.
2. Participant opens `http://<server-ip>:8000/?view=participant`, types the code (or opens the
   link), consents and chats. The dashboard shows them as online.
3. If the participant's connection drops (hotspot blip, sleep, refresh) the page reconnects by
   itself and restores the chat. The server waits `ATTACK_AGENT_PARTICIPANT_GRACE_SECONDS`
   (default 120) before aborting a participant who doesn't come back.

### Previous sessions and rejoining

Every session is checkpointed to `outputs/checkpoints/<session>.json` after each turn and phase,
so nothing is lost if the server restarts.

- **Participant rejoining:** they open the participant page and enter the **same code**. The chat
  is restored and continues where it stopped: after a dropped connection, a refresh, a timeout
  (more than `ATTACK_AGENT_PARTICIPANT_GRACE_SECONDS` away) or a server restart. A session
  interrupted during the scenario restarts the scenario from its first message.
- **Researcher:** the dashboard's **Previous sessions** panel lists every session (live,
  checkpointed and saved), with code, time, status (live / complete / aborted / interrupted),
  replies, outcome and device. **Open** shows it, **Resume** makes an aborted or interrupted
  session live again (needed if the participant pressed *Leave study*), **report** opens its
  report. API: `GET /sessions/history`, `POST /sessions/{id}/reopen`.
- Deleting a session (`DELETE /sessions/{id}`, or a participant's data) also deletes its checkpoint.

Agent messages adapt to the participant's device (shorter on phones); the device is stored with
the session. The simulated request arrives as an ordinary message from a new contact
("Chris · IT Support") so it doesn't stand out as the test; the debrief explains it afterwards.

### Monitoring every laptop

Run the monitor on **each** laptop (model nodes and the server). It needs only `uv`, which fetches
Python and `psutil` by itself:

```bash
# install uv if missing
#   macOS / Linux:  curl -LsSf https://astral.sh/uv/install.sh | sh
#   Windows (PowerShell):  powershell -c "irm https://astral.sh/uv/install.ps1 | iex"

bash run.sh monitor --server http://<server-ip>:8000 --token <admin token> --name mac
```

Use a different `--name` per machine (e.g. `windows`, `gpubox`, `mac`). Model-only laptops do
**not** need the repo, just this one file:

```bash
# macOS / Linux
curl -LO https://raw.githubusercontent.com/Rahul-aithal/attack-agent/main/scripts/node_monitor.py
uv run node_monitor.py --server http://<server-ip>:8000 --token <admin token> --name gpubox
```

```powershell
# Windows (PowerShell)
iwr https://raw.githubusercontent.com/Rahul-aithal/attack-agent/main/scripts/node_monitor.py -OutFile node_monitor.py
uv run node_monitor.py --server http://<server-ip>:8000 --token <admin token> --name windows
```
Every 2 s it
reports CPU, RAM, swap, battery, network, NVIDIA GPU utilisation / VRAM / temperature / power
(via `nvidia-smi`) and the models Ollama has loaded (with how much sits in GPU memory).

The researcher dashboard then shows, live over a WebSocket:

- **Machines**: the above per laptop, flagged red if a laptop stops reporting.
- **Model activity**: every model call as it runs (role, node, model, elapsed time), recent calls,
  and per role/node/model totals (calls, average latency, failures).
- **Sessions**: join code, phase, participant online/offline, chat replies, questionnaire
  progress (n/50, live).
- **Session view**: live transcript, trait radar, convergence, twin vs outcome, and an optional
  **steering** panel: topic coverage per trait, "ask next" on a trait, a one-off instruction for
  the next reply, or end the chat early. Every intervention is logged with the session
  (`researcher_steered`, `interventions`) and the study report leaves steered sessions out of the
  headline figures.

### Reports

Reports are generated as **Markdown** from the database (so they survive restarts). A PDF is only
rendered when you ask for one.

- Per session: dashboard → **Report: view · .md · PDF** (on finished sessions), or
  `GET /sessions/{id}/report` (`?format=pdf` for PDF).
- Whole study: dashboard → **Study report**, or `GET /report` (`&synthetic=true` to include
  simulated participants).

On a phone hotspot use each laptop's local IP (turn off "AP/client isolation" on Android); on
shared Wi-Fi use Tailscale `100.x` addresses so the unauthenticated Ollama port isn't exposed.

Routing lives in `deploy.yaml`: each role lists `node/model` routes in priority order, with a global
`fallback` chain. If a node fails a health check or a call, the next route is used, then the
fallback, then (optionally) a cloud key. Reasoning models (e.g. qwen3) are called with
`think: false` to keep replies fast.

### BYOK (optional cloud fallback)

Add `openai` / `anthropic` / `gemini` nodes in `deploy.yaml` with `api_key_env: OPENAI_API_KEY`
(etc.), or add a node live from the researcher UI. Keys are held in memory per process only, never
written to disk or logs, and redacted from exports.

---

## The study flow

1. **Consent**: explicit opt-in before anything runs.
2. **Profiling**: casual chat; each turn updates a Beta posterior per trait. The participant never
   sees their live profile (it would bias them); researchers do. The chat ends when the profile is
   confident, at 30 replies, or after `ATTACK_AGENT_CHAT_TIME_LIMIT_MINUTES` (default 15; `0` for
   none), whichever comes first.
3. **Twin handoff**: the profile and the participant's own messages build a persona; the twin
   simulates the reply `ATTACK_AGENT_TWIN_SAMPLES` times (default 3), the judge classifies each,
   and the majority is the prediction (confidence = agreement). If the twin or judge model is
   unavailable this is marked as a fallback and the session gets no MATCH/MISS score.
4. **Simulation**: a principle is chosen (`selection_mode`); the actor sends a harmless, safety-
   filtered message; up to `scenario_max_exchanges` turns.
5. **Evaluation**: real outcome judged; `match_flag` = (twin prediction == real outcome).
6. **Questionnaire**: IPIP-50 self-report (the accuracy ground truth), given *after* the chat.
7. **Debrief**: what the session was, and that it was fictional.

---

## API

`POST /sessions` · `GET /sessions/{id}` · `WS /sessions/{id}/stream` (events out, messages in) ·
`POST /sessions/{id}/questionnaire` · `POST /sessions/{id}/abort` · `GET /sessions/{id}/export` ·
`GET /nodes` · `PUT /routing` · `POST /byok` · `GET|POST /experiments` · `GET /export.csv` ·
`DELETE /sessions/{id}` · `DELETE /participants/{id}` (delete-my-data) · `GET /join/{code}` ·
`GET /sessions` · `WS /admin/stream` (dashboard feed) · `POST|GET /telemetry` ·
`GET /sessions/{id}/report` · `GET /report` · `GET /sessions/history` ·
`POST /sessions/{id}/reopen`.

Researcher endpoints require the admin token (`X-Admin-Token` header or `?admin_token=`). Interactive
docs at `/docs`. Participant streams never carry live trait data.

---

## Evaluation & analysis

```bash
# Generate sessions with synthetic personas of known traits (needs model nodes up)
bash run.sh eval --personas all --repeats 3 --experiment accuracy
bash run.sh eval --profiler v1 --experiment ablation_v1      # ablation example
bash run.sh eval --help                                      # all options

# Tables/figures from SQLite
bash run.sh analysis accuracy       # Pearson r + MAE per trait vs ground truth
bash run.sh analysis calibration    # error by confidence bin
bash run.sh analysis twin_match     # match rate + confusion matrix by selection mode
bash run.sh analysis ablations --key profiler_version
```

---

## Development

```bash
uv sync
bash run.sh test        # fully offline (fake model provider)
bash run.sh lint
bash run.sh docs build  # documentation site; fails on broken links
cd web && bun install && bun run build
```

## Ethics

Consent before, debrief after; harmless fictional scenarios only; a safety filter blocks any request
for real secrets or real URLs; all data local unless a cloud model or database is chosen; participants can abort anytime and request deletion.
This is a **defensive** study, measuring susceptibility to improve awareness and training.
