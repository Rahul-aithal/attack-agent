#!/usr/bin/env bash
# Ask every model that any role (or fallback) routes to for a short reply. Each is tried on its own,
# so a broken route cannot hide behind a healthy backup. Stops with exit status 1 if any fails.
# Cloud nodes are not tested. Embedding models (role "embed") are asked for an embedding instead,
# and only warn when broken: without them the repeat check falls back to comparing words.
set -e
cd "$(dirname "$0")/.."
source scripts/_models.sh

timeout="$(setting ATTACK_AGENT_REQUEST_TIMEOUT 180)"
list="$(list_models)"
failed=0

# every role needs a route of its own or a fallback
for role in $ROLES; do
    if ! echo "$list" | grep -qE "^route ($role|fallback) "; then
        echo "FAIL  role '$role' has no usable route"
        failed=1
    fi
done

# one at a time: models sharing a laptop GPU would slow each other into timeouts
while read -r node model use; do
    [ -n "$node" ] || continue
    read -r kind url <<<"$(echo "$list" | awk -v n="$node" '$1 == "node" && $2 == n { print $3, $4 }')"
    url="${url%/}"
    if [ "$kind" != "ollama" ]; then
        echo "SKIP  $node/$model  ($kind node, not tested)"
        continue
    fi
    if ! curl -sf --max-time 4 "$url/api/tags" >/dev/null; then
        echo "FAIL  $node/$model"
        echo "      Ollama not reachable at $url"
        failed=1
        continue
    fi
    if [ "$use" = "embed" ]; then
        body="{\"model\":\"$model\",\"input\":[\"hello\"]}"
        reply="$(curl -sS --max-time "${timeout%.*}" -w '\n%{http_code}' "$url/api/embed" -d "$body" 2>&1)" || true
        if [ "${reply##*$'\n'}" = "200" ]; then
            echo "OK    $node/$model  (embeddings)"
        else
            echo "WARN  $node/$model  (embeddings unavailable: repeat check will compare words only)"
            echo "      ${reply%$'\n'*}" | head -c 300
            echo
        fi
        continue
    fi
    body="{\"model\":\"$model\",\"stream\":false,\"think\":false,\"messages\":[{\"role\":\"user\",\"content\":\"Reply with the single word OK.\"}]}"
    reply="$(curl -sS --max-time "${timeout%.*}" -w '\n%{http_code}' "$url/api/chat" -d "$body" 2>&1)" || true
    if [ "${reply##*$'\n'}" = "200" ]; then
        echo "OK    $node/$model"
    else
        echo "FAIL  $node/$model"
        echo "      ${reply%$'\n'*}" | head -c 300
        echo
        failed=1
    fi
done <<<"$(echo "$list" | awk '$1 == "route" { print $3, $4, ($2 == "embed" ? "embed" : "chat") }' | sort -u)"

if [ "$failed" -ne 0 ]; then
    echo "!! Not every model is running. Stopping." >&2
    exit 1
fi
echo "All tested models are running."
