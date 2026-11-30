---
title: Files and outputs
description: Files read and written
order: 3
---

# Files and outputs

Paths are relative to the directory the program is started in.

| Path | Direction | Contents |
|---|---|---|
| `.env` | read | settings |
| `deploy.yaml` | read | model routing |
| `web/dist/` | read | built web UI |
| `outputs/attack_agent.db` | read, write | SQLite database |
| `outputs/checkpoints/<session>.json` | read, write | session state |
| `outputs/twin_data.txt` | write | latest profile hand-off, overwritten each session |
| `outputs/twin_prediction.txt` | read | optional manual prediction override |
| `outputs/logs/attack_agent_*.log` | write | terminal client logs |
| `outputs/analysis/*.csv` | write | analysis results |
| `src/attack_agent/config_data/strategy_map.yaml` | read | trait-to-principle map |

Session IDs look like `sess_YYYYMMDD_HHMMSS_ffffff` (UTC).

## Backup

Stop the server, then copy `outputs/`.
