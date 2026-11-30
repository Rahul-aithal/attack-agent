---
title: LLM providers and routing
description: Roles, provider adapters, fallback and adding a provider
order: 3
---

# LLM providers and routing

## Roles

| Role | Used by | Temperature |
|---|---|---|
| `agent` | chat replies and scenario messages | 0.7 |
| `extractor` | signal extraction | 0.2 |
| `twin` | persona simulation | 0.8 |
| `judge` | classifying simulated and real replies | 0.2 |
| `sim_participant` | synthetic participants | 0.7 chat, 0.2 questionnaire |

## Components

| File | Contents |
|---|---|
| `llm/base.py` | `Provider` interface, `extract_json`, `<think>` filtering, SSE parsing |
| `llm/providers.py` | the four adapters and `make_provider` |
| `llm/router.py` | `Router`, `Route`, `LLMCallRecord`, health checks, fallback |
| `llm/__init__.py` | `RoleClient`: `chat_text`, `chat_json`, `stream` for one role |

## Provider kinds

| `kind` | Adapter | Default URL | JSON mode |
|---|---|---|---|
| `ollama` | native `/api/chat` | `http://localhost:11434` | schema or `json` |
| `openai` | OpenAI-compatible | `https://api.openai.com/v1` | `response_format`, retried without it on 4xx |
| `groq` | OpenAI-compatible | `https://api.groq.com/openai/v1` | same |
| `openrouter` | OpenAI-compatible | `https://openrouter.ai/api/v1` | same |
| `lmstudio` | OpenAI-compatible | `http://localhost:1234/v1` | same |
| `openai_compat` | OpenAI-compatible | none, `url` required | same |
| `anthropic` | Messages API | `https://api.anthropic.com` | prompt only |
| `gemini` | `generateContent` | `https://generativelanguage.googleapis.com/v1beta` | JSON MIME type |

Ollama requests send `think: false`, and any `<think>` block is stripped.

## Dispatch

For each route of a role, in order:

1. Skip it if the node is marked down (recorded as a failed call, so fallbacks are visible).
2. Call it. On an error, mark the node down (unless the model is merely missing) and continue.
3. If every route fails, raise `RoutingError`.

Special cases:

- `chat_json` that returns unparseable text is repaired on the **same** route
  (`json_repair_retries`), then returns `None`.
- A stream that fails after producing text is not retried elsewhere.
- Health results are cached for 20 s; a node is down after two consecutive failed checks.

Each call produces an `LLMCallRecord` (role, node, model, kind, latency, success, parse success,
session ID) that feeds the dashboard and the `llm_calls` table. The session ID travels in the
`current_session_id` context variable.

## Adding a provider

1. Subclass `Provider` and implement `chat_text`, `stream`, `list_models` and `_health_request`;
   override `chat_json` if the API has a JSON mode.
2. Add it to `PROVIDER_KINDS` (and `DEFAULT_URLS`).
3. Add the kind to the dashboard selector in `web/src/components/Researcher.tsx`.
4. Test it with an `httpx` mock transport passed as `transport=`.
