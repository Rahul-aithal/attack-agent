---
title: Troubleshooting
description: Symptoms, causes and fixes
order: 6
---

# Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| "Token not accepted" | token changed on restart | copy it again, or set `ATTACK_AGENT_ADMIN_TOKEN` |
| `/` returns JSON saying the web UI is not built | `web/dist` missing | restart with `bash run.sh serve`, which builds it, from the repo root |
| Node `down` | Ollama not running or not reachable | `curl http://<ip>:11434/api/tags`; check `OLLAMA_HOST`, firewall, IP |
| unsure which model is broken | | `bash run.sh check` on the server |
| `model missing` | model not pulled on that node | `ollama pull <model>` there |
| Alex repeats stock lines such as "I lost my train of thought" | every route for `agent` failed | check **Model activity** for errors |
| "Not a real prediction" | twin or judge failed, or twin disabled | check those nodes; these sessions are unscored |
| Every session has the same prediction | `outputs/twin_prediction.txt` exists | delete it |
| Very slow replies | model too large for GPU memory | use a smaller model; check "% on GPU" under Machines |
| "No session with that code" | typo, or session deleted or its checkpoint moved | check **Previous sessions** |
| No report link | session not finished | finish or abort it |
| New session fails with 403 | public sessions disabled | set `ATTACK_AGENT_PUBLIC_SESSIONS=true` |
| Cloud node has no key | key written only in `.env` | **export** it in the shell, see [deploy.yaml](../reference/deploy-yaml.md#api-keys) |
| **.md** or **PDF** says saved but no file appears | the browser saved it to its downloads folder, or asks before downloading | check the browser's downloads list; in an in-app browser use **view** instead |
| Chats end sooner than expected | time limit reached | see why in the session report; raise `ATTACK_AGENT_CHAT_TIME_LIMIT_MINUTES`, or `0` for none |
| Terminal client stops responding during the request | empty line or `/status` was entered | press Ctrl+C |
| `monitor: token rejected` | stale token | restart the monitor with the current token |
| Imports fail after copying the repo | broken `.venv` | `bash run.sh serve` repairs it; otherwise `rm -rf .venv && uv sync` |
| `run.sh: unknown command` | typo, or an old checkout without `run.sh` | `bash run.sh help`; `git pull` |
| `bash: run.sh: No such file` | not in the repository root | `cd` into the cloned folder first |
| `no such column` after an update | database schema changed; there are no migrations | use a new database file, keep the old one |
