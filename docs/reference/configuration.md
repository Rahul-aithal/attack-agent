---
title: Configuration
description: Every setting and its default
order: 1
---

# Configuration

Settings come from, highest priority first:

1. environment variables prefixed `ATTACK_AGENT_`;
2. a `.env` file in the current directory;
3. defaults in `src/attack_agent/config.py`.

Settings are read once at startup, so restart after a change. Model routing across machines is in
[deploy.yaml](deploy-yaml.md).

```bash
cp .env.example .env
ATTACK_AGENT_MAX_TURNS=12 bash run.sh serve    # one-off override
```

## Single-machine models

| Variable | Default | Meaning |
|---|---|---|
| `ATTACK_AGENT_MODEL_NAME` | `llama3.2:3b` | model used by every role without deploy.yaml |
| `ATTACK_AGENT_EMBED_MODEL` | `nomic-embed-text` | `embed` role model without deploy.yaml |
| `ATTACK_AGENT_OLLAMA_HOST` | `http://localhost:11434` | Ollama URL without deploy.yaml |
| `ATTACK_AGENT_DEPLOY_FILE` | `deploy.yaml` | routing file path |

## Model calls

| Variable | Default | Meaning |
|---|---|---|
| `ATTACK_AGENT_TEMPERATURE` | `0.7` | default chat temperature |
| `ATTACK_AGENT_ANALYSIS_TEMPERATURE` | `0.2` | temperature for JSON analysis |
| `ATTACK_AGENT_REQUEST_TIMEOUT` | `180.0` | model request timeout, seconds |
| `ATTACK_AGENT_HEALTH_TIMEOUT` | `4.0` | health check timeout, seconds |
| `ATTACK_AGENT_HEALTH_CACHE_SECONDS` | `20.0` | how long health results are cached |
| `ATTACK_AGENT_JSON_REPAIR_RETRIES` | `1` | retries for invalid JSON |

## Stop rule

| Variable | Default | Meaning |
|---|---|---|
| `ATTACK_AGENT_MIN_TURNS` | `8` | minimum replies before profiling may stop |
| `ATTACK_AGENT_MAX_TURNS` | `30` | hard limit of profiling replies |
| `ATTACK_AGENT_TRAIT_CONFIDENCE_THRESHOLD` | `0.5` | confidence for a trait to count |
| `ATTACK_AGENT_MIN_TRAITS_ABOVE_THRESHOLD` | `4` | traits that must count |
| `ATTACK_AGENT_AVG_CONFIDENCE_THRESHOLD` | `0.55` | required average confidence |
| `ATTACK_AGENT_STABILITY_THRESHOLD` | `0.75` | required stability |
| `ATTACK_AGENT_STOPPING_RULE` | `true` | `false` always runs to `max_turns` |
| `ATTACK_AGENT_CHAT_TIME_LIMIT_MINUTES` | `15` | hard time limit for the profiling chat; `0` turns it off. Ignored by `attack-agent-eval` |

## Profiler

| Variable | Default | Meaning |
|---|---|---|
| `ATTACK_AGENT_PROFILER_VERSION` | `beta` | `beta` or `v1` |
| `ATTACK_AGENT_BETA_PRIOR_ALPHA` | `2.0` | **currently unused** |
| `ATTACK_AGENT_BETA_PRIOR_BETA` | `2.0` | **currently unused** |
| `ATTACK_AGENT_BETA_EVIDENCE_WEIGHT` | `1.5` | weight per evidence |
| `ATTACK_AGENT_BETA_CONTRADICTION_PENALTY` | `0.5` | confidence loss from contradiction |
| `ATTACK_AGENT_MAX_CONFIDENCE` | `0.95` | confidence cap |
| `ATTACK_AGENT_STABILITY_WINDOW` | `4` | scores used for stability |
| `ATTACK_AGENT_STABILITY_SCALE` | `5.0` | stability sensitivity |
| `ATTACK_AGENT_V1_STEP` | `0.18` | v1 score step |
| `ATTACK_AGENT_V1_CONFIDENCE_RATE` | `0.35` | confidence growth rate (used by **both** profilers) |

## Conversation planning

| Variable | Default | Meaning |
|---|---|---|
| `ATTACK_AGENT_PLANNER_ENABLED` | `true` | plan each chat reply with the `planner` role |
| `ATTACK_AGENT_SHARE_REPLY_EVERY` | `3` | one profiling reply in this many reacts and shares instead of asking (after a rich answer); `0` or `1` = always ask |
| `ATTACK_AGENT_SEMANTIC_REPEAT_THRESHOLD` | `0.8` | cosine similarity at which a question repeats an earlier one; tune with the `similarity` in `agent_rewrite` events |

## Consistency flags

| Variable | Default | Meaning |
|---|---|---|
| `ATTACK_AGENT_CONSISTENCY_CHECK_ENABLED` | `true` | check each chat answer for a contradiction with earlier ones, in the background, on the `planner` route (1-2 model calls per answer) |
| `ATTACK_AGENT_CONSISTENCY_TRAIT_GAP` | `0.3` | flag a trait when its IPIP-50 and inferred scores differ by this much (0-1 scale; 0.3 is 1.2 points on 1-5) |
| `ATTACK_AGENT_CONSISTENCY_CAUTION_SCORE` | `0.7` | questionnaire conscientiousness at which a SUCCESS outcome is flagged as caution vs outcome |

## Weakness / training needs report

| Variable | Default | Meaning |
|---|---|---|
| `ATTACK_AGENT_TRAINING_TRAIT_LEVEL` | `0.65` | a confident trait score at or above this is high, at or below 1 minus this is low (0-1 scale) |

## Signal extraction

| Variable | Default | Meaning |
|---|---|---|
| `ATTACK_AGENT_EXTRACTOR_MODE` | `llm` | `llm` or `keyword` |
| `ATTACK_AGENT_MIN_EVIDENCE_STRENGTH` | `0.4` | weaker LLM signals are dropped |
| `ATTACK_AGENT_KEYWORD_MIN_HITS` | `2` | keyword hits needed |

## Strategy and scenario

| Variable | Default | Meaning |
|---|---|---|
| `ATTACK_AGENT_STRATEGY_MAP_FILE` | `empty` | custom strategy map; empty uses the packaged one |
| `ATTACK_AGENT_SELECTION_MODE` | `literature_map` | `literature_map`, `twin_driven`, `random`, `fixed:<principle>` |
| `ATTACK_AGENT_SCENARIO_SENDER` | `agent` | `agent` or `contact` |
| `ATTACK_AGENT_SCENARIO_LEAD_IN_TURNS` | `1` | warm-up messages before the ask (agent mode only) so it does not come out of nowhere; `0` = ask straight away |
| `ATTACK_AGENT_SCENARIO_MAX_EXCHANGES` | `2` | request and follow-ups |
| `ATTACK_AGENT_SAFETY_MAX_REGENERATIONS` | `3` | attempts before the safe fallback |
| `ATTACK_AGENT_SIMULATED_DOMAIN` | `portal.simulated-link.example.com` | fictional page used when no real link is configured |
| `ATTACK_AGENT_LANDING_URL_BASE` | `""` (off) | opt-in: your own HTTPS base for a real study link `<base>/v/<token>` whose visit is recorded; empty = fully simulated, self-reported. Needs ethics approval and consent/debrief cover (see [Participant guide](../user-manual/participant.md)) |

## Session flow

| Variable | Default | Meaning |
|---|---|---|
| `ATTACK_AGENT_QUESTIONNAIRE_ENABLED` | `true` | run the IPIP-50 |
| `ATTACK_AGENT_TWIN_ENABLED` | `true` | run the digital twin |
| `ATTACK_AGENT_TWIN_SAMPLES` | `3` | simulations per prediction |
| `ATTACK_AGENT_TWIN_TEMPERATURE` | `0.45` | twin sampling temperature; higher makes small models drift off-topic |

## Storage

| Variable | Default | Meaning |
|---|---|---|
| `ATTACK_AGENT_OUTPUT_DIR` | `outputs` | checkpoints and hand-off files |
| `ATTACK_AGENT_LOG_DIR` | `outputs/logs` | terminal client logs |
| `ATTACK_AGENT_DATABASE` | `sqlite` | `sqlite` uses `DATABASE_URL`; `neon` uses `NEON_URL` ([Neon](../developer-manual/storage.md#using-neon)) |
| `ATTACK_AGENT_DATABASE_URL` | `sqlite:///outputs/attack_agent.db` | SQLAlchemy URL |
| `ATTACK_AGENT_NEON_URL` | empty | Neon connection string; holds a password |

## Server

| Variable | Default | Meaning |
|---|---|---|
| `ATTACK_AGENT_API_HOST` | `0.0.0.0` | bind address |
| `ATTACK_AGENT_API_PORT` | `8000` | port |
| `ATTACK_AGENT_ADMIN_TOKEN` | `empty` | legacy shared token for scripts, sent as the `X-Admin-Token` header (admin role); empty generates a random one. Prefer accounts |
| `ATTACK_AGENT_ADMIN_USERNAME` | `admin` | username of the first admin account, seeded when the account table is empty |
| `ATTACK_AGENT_ADMIN_PASSWORD` | `empty` | password for that first admin; set it in `.env` for a stable login (empty = no account seeded) |
| `ATTACK_AGENT_AUTH_TTL_HOURS` | `12.0` | how long a login cookie stays valid |
| `ATTACK_AGENT_AUTH_COOKIE_SECURE` | `false` | set `true` behind HTTPS so the cookie is HTTPS-only |
| `ATTACK_AGENT_PARTICIPANT_GRACE_SECONDS` | `120.0` | rejoin window before abort |
| `ATTACK_AGENT_PUBLIC_SESSIONS` | `true` | allow `POST /sessions` |
| `ATTACK_AGENT_CORS_ORIGINS` | `*` | comma-separated origins |
| `ATTACK_AGENT_WEB_DIST` | `web/dist` | built web UI folder |

> [!NOTE]
> Changing `ATTACK_AGENT_OUTPUT_DIR` does not move the database or logs; set
> `ATTACK_AGENT_DATABASE_URL` and `ATTACK_AGENT_LOG_DIR` too. `bash run.sh serve` prints the port from the
> shell environment only, so a port set in `.env` is used but not shown by the script.
