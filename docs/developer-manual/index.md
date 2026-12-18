---
title: Developer manual
description: Architecture, design rules and repository layout
order: 0
sidebarLabel: Overview
---

# Developer manual

One async **session engine** runs the study. The web API, the terminal client and the evaluation
runner are thin clients of it.

```mermaid
flowchart TD
  subgraph Clients
    WEB[React web UI]
    CLI[cli/chat.py]
    EVAL[evaluation/run.py]
  end
  WEB <-->|HTTP + WebSocket| API[api/app.py and api/manager.py]
  API --> ENG
  CLI --> ENG
  EVAL --> ENG
  ENG[engine/session_engine.py] --> LOOP[react/loop.py]
  LOOP --> EXT[signal_extractor] --> PROF[profiler] --> VAL[validator]
  LOOP --> CONV[conversation]
  ENG --> SEL[strategy_selector] --> SIM[simulator]
  ENG --> TWIN[twin]
  ENG --> JUDGE[evaluator]
  ENG --> Q[questionnaire]
  ENG --> CONS[consistency] & TRAIN[training report]
  ENG --> CKPT[(checkpoints JSON)]
  API --> DB[(SQLite)]
  CLI --> DB
  EVAL --> DB
  CONV & EXT & SIM & TWIN & JUDGE --> ROUTER[engine/llm Router]
  ROUTER --> N[Ollama / OpenAI-compatible / Anthropic / Gemini]
```

## Design rules

- **Engines know roles, not machines.** Each component receives a `RoleClient`; routing decides
  which node and model answer.
- **The engine emits events and accepts input.** It never prints or touches HTTP.
- **A model failure must not end a session.** Every model step has a fallback, and fallbacks are
  labelled so they are not mistaken for results.
- **State is one Pydantic object** (`AgentState`), checkpointed to disk.
- **Participants must not see their profile** during the chat.
- **Constants live in `config.py`** so experiments can sweep them.

## Repository layout

```text
src/attack_agent/
  config.py            settings (ATTACK_AGENT_*)
  state.py             AgentState
  server.py, main.py   entry points
  api/                 FastAPI app and SessionManager
  cli/                 terminal client
  react/loop.py        observe → reason → act
  engine/              session engine, chat, extraction, profiling, twin, scenario, judge,
                       consistency flags, training report
    llm/               providers and router
  schemas/             Pydantic models and enums
  storage/             SQLModel tables, repository, checkpoints, researcher auth
  io/                  twin hand-off file, manual prediction reader, session log builder
  data/ipip50.py       questionnaire items
  config_data/         strategy_map.yaml
  evaluation/          synthetic personas and batch runner
  reports.py           Markdown and PDF reports
web/                   Vite + React + TypeScript + Tailwind + Recharts
analysis/              metric scripts over SQLite
scripts/               start-up and monitoring scripts, called by run.sh
run.sh                 single entry point: bash run.sh help
tests/                 offline test suite
docs/                  this site (VitePress)
```

## Reading order for newcomers

1. `schemas/` and `state.py`: the vocabulary.
2. `engine/session_engine.py`: the whole flow.
3. `react/loop.py` and the engine modules it calls.
4. `engine/llm/router.py`.
5. `api/app.py`, then `api/manager.py`.
6. `web/src/useSession.ts`: how events become UI.
