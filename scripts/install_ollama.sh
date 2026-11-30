#!/usr/bin/env bash
# Set up this machine: install Ollama, start it, and pull the models it needs.
#   with deploy.yaml     every model the roles and fallback route to this machine's node (found by
#                        its IP address, or named as the first argument)
#   without deploy.yaml  ATTACK_AGENT_MODEL_NAME (shell, then .env, default llama3.2:3b)
set -e
cd "$(dirname "$0")/.."

source scripts/_models.sh

die() { echo "!! $*" >&2; exit 1; }

# This machine's non-loopback IP addresses (Linux, macOS, Git Bash).
local_ips() {
    { hostname -I 2>/dev/null || ifconfig 2>/dev/null | awk '$1 == "inet" { print $2 }' \
        || ipconfig | grep IPv4 | sed 's/.*: //'; } | tr -d '\r' | tr ' ' '\n' \
        | grep -vE '^(127\.|::1$|$)' || true
}

# Work out the models first, so a wrong node name fails before anything is installed.
list="$(list_models)"
node="${1:-}"
if [ ! -f "$DEPLOY_FILE" ]; then
    [ -z "$node" ] || die "a node name needs a deploy file, but $DEPLOY_FILE does not exist"
    node=local
else
    nodes="$(echo "$list" | awk '$1 == "node" && $3 == "ollama" { print $2, $4 }')"
    if [ -z "$node" ]; then
        # match by IP address; a localhost URL means "the server", so it identifies no machine
        ips="$(local_ips)"
        node="$(echo "$nodes" | while read -r name url; do
            host="${url#*://}"; host="${host%%[:/]*}"
            if echo "$ips" | grep -qxF "$host"; then echo "$name"; fi
        done)"
        [ "$(echo "$node" | wc -w)" -eq 1 ] || die "cannot tell which node this machine is from its IP address.
Name it: bash run.sh install <node>   (a localhost URL means the server machine)
$nodes"
    fi
    echo "$nodes" | awk -v n="$node" '$1 == n { found = 1 } END { exit !found }' \
        || die "'$node' is not an Ollama node in $DEPLOY_FILE:
$nodes"
    echo "==> This machine is node '$node' in $DEPLOY_FILE."
fi
models="$(echo "$list" | awk -v n="$node" '$1 == "route" && $3 == n { print $4 }' | sort -u)"
[ -n "$models" ] || echo "    No role routes to it, so there is nothing to pull."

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

for model in $models; do
    echo "==> Pulling $model (this may take a few minutes)..."
    ollama pull "$model"
done

echo ""
echo "==> Done. Verify with:  ollama list"
if [ -f "$DEPLOY_FILE" ]; then
    echo "    If the server reaches this machine over the network, Ollama must listen with"
    echo "    OLLAMA_HOST=0.0.0.0 (see docs/user-manual/multi-machine.md)."
fi
echo "    On the server machine, start the web app:  bash run.sh serve"
echo "    or one terminal session:                   bash run.sh chat"
