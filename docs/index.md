---
title: Attack Agent Documentation
description: What the project is and where to start
---

# Attack Agent Documentation

A **defensive, consent-based research prototype** (Final Year Project). A conversational agent
estimates a consenting participant's **Big Five** personality traits from casual chat, a **digital
twin** predicts how that person will react to a **harmless simulated request**, and the prediction is
compared with what really happens. A personality questionnaire taken afterwards gives the ground
truth for measuring accuracy.

> [!IMPORTANT]
> Every scenario is fictional. The only task ever requested is to open a simulated page and reply
> with the sticker number on the bottom of a laptop. Participants consent first and are debriefed
> afterwards. Do not use this system on anyone who has not consented, or without the ethics approval
> your institution requires.

## Where to start

| You want to… | Read |
|---|---|
| Get it running for the first time | [Getting started](getting-started.md) |
| Run study sessions | [User manual](user-manual/index.md) |
| Change the code | [Developer manual](developer-manual/index.md) |
| Call the server from your own code | [API reference](api/index.md) |
| Look up a setting or file | [Reference](reference/index.md) |
| Find a command | [Command line](api/cli.md) (`bash run.sh help`) |

## The short version

```bash
bash run.sh install    # Ollama and a small model
bash run.sh serve      # web app on :8000, prints the admin token
```

Open `/?view=researcher` to create a session and `/?view=participant` to join it. The full
walkthrough is in [Getting started](getting-started.md). Press <kbd>/</kbd> or <kbd>Ctrl</kbd>+<kbd>K</kbd>
to search these docs.

## For AI agents

Start with `AGENTS.md` in the repository root. This site also offers `llms.txt` (an index),
`llms-full.txt` (all pages in one file) and the Markdown source of every page: use the **copy icon**
beside any title, or add `.md` to the address.

## The study in one picture

```mermaid
flowchart LR
  A[Consent] --> B[Profiling chat]
  B --> C[Digital twin predicts]
  C --> D[Simulated request]
  D --> E[Judge the real outcome]
  E --> F[IPIP-50 questionnaire]
  F --> G[Debrief]
```
