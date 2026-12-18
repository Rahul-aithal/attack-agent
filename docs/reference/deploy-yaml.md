---
title: deploy.yaml
description: Model routing file
order: 2
---

# deploy.yaml

Optional. It lives in the directory you start the server from (or `ATTACK_AGENT_DEPLOY_FILE`).
Without it, every role uses one local Ollama (`ATTACK_AGENT_OLLAMA_HOST`,
`ATTACK_AGENT_MODEL_NAME`). It is git-ignored; start from `deploy.example.yaml`.

```yaml
nodes:
  windows: {kind: ollama, url: http://192.168.43.20:11434}
  gpubox:  {kind: ollama, url: http://192.168.43.10:11434}
  mac:     {kind: ollama, url: http://localhost:11434}
  # anthropic: {kind: anthropic, api_key_env: ANTHROPIC_API_KEY}

roles:
  agent:           [windows/qwen3:8b]
  extractor:       [windows/qwen3:8b]
  twin:            [gpubox/gemma3:4b]
  judge:           [mac/phi4-mini, gpubox/gemma3:4b]
  sim_participant: [gpubox/gemma3:4b]
  planner:         [gpubox/gemma3:4b]     # optional; defaults to the judge routes
  embed:           [mac/nomic-embed-text] # optional; never gets the fallback chain

fallback:
  - gpubox/llama3.2:3b
  - mac/phi4-mini
```

## `nodes.<name>`

| Key | Default | Meaning |
|---|---|---|
| `kind` | `ollama` | [provider kind](../developer-manual/llm-routing.md#provider-kinds) |
| `url` | per kind | endpoint; include `/v1` for OpenAI-compatible servers |
| `api_key_env` | none | environment variable holding the key |
| `api_key` | none | literal key; avoid |
| `timeout` | `request_timeout` | seconds |

## `roles`

Each role lists routes in priority order, as `node/model` or `{node: x, model: y}`. The text before
the first `/` is the node, so model names may contain `/`. `bash run.sh install` and
`bash run.sh check` read only the `node/model` form.

`planner` without routes borrows the `judge` routes. `embed` must name an embedding model and is
optional.

## `fallback`

Appended to every role except `embed`. Routes naming undefined nodes are dropped silently; a warning is logged only
if a role ends up with no route at all.

## API keys

`api_key_env` reads the **process environment**. A key written only in `.env` is not picked up.
Export it first:

```bash
export ANTHROPIC_API_KEY=...
bash run.sh serve
# or load the whole file: set -a; source .env; set +a
```

> [!CAUTION]
> A cloud node receives conversation text. See [privacy](../user-manual/reports-and-data.md#privacy-and-ethics).
