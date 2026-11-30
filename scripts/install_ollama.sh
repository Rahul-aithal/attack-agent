#!/usr/bin/env bash
# Single-machine setup: install Ollama, start it, and pull the one model every role uses when there
# is no deploy.yaml. That model is ATTACK_AGENT_MODEL_NAME (shell, then .env, default llama3.2:3b).
# For the multi-machine setup use `bash run.sh node <model>...` on each model machine instead.
set -e
cd "$(dirname "$0")/.."

model="${ATTACK_AGENT_MODEL_NAME:-}"
if [ -z "$model" ] && [ -f .env ]; then
    model="$(grep -E '^[[:space:]]*ATTACK_AGENT_MODEL_NAME=' .env | tail -1 | cut -d= -f2- \
        | sed -e 's/[[:space:]]*#.*$//' -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e 's/^["'\'']//' -e 's/["'\'']$//')"
fi
model="${model:-llama3.2:3b}"

if [ -f deploy.yaml ]; then
    echo "!! deploy.yaml exists, so the server routes each role to the models listed there and"
    echo "   ignores ATTACK_AGENT_MODEL_NAME. On each model machine run instead:"
    echo "     bash run.sh node <model>...      (e.g. bash run.sh node gemma3:4b llama3.2:3b)"
    echo "   Continuing with the single-machine install anyway."
    echo ""
fi

echo "==> Installing Ollama..."
if command -v ollama >/dev/null 2>&1; then
    echo "Ollama already installed."
else
    curl -fsSL https://ollama.com/install.sh | sh
fi

echo "==> Starting Ollama server (if not running)..."
if ! curl -s http://localhost:11434/api/tags >/dev/null 2>&1; then
    nohup ollama serve >/dev/null 2>&1 &
    for i in $(seq 1 15); do
        if curl -s http://localhost:11434/api/tags >/dev/null 2>&1; then
            echo "Ollama server is up."
            break
        fi
        sleep 1
    done
else
    echo "Ollama server already running."
fi

echo "==> Pulling model $model (ATTACK_AGENT_MODEL_NAME; this may take a few minutes)..."
ollama pull "$model"

echo ""
echo "==> Done. Verify with:  ollama list"
echo "    Then start the web app:  bash run.sh serve"
echo "    or one terminal session: bash run.sh chat"
