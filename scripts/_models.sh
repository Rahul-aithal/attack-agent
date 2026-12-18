# Which models run where. Sourced by install_ollama.sh and check_llms.sh from the repo root.
#
# list_models prints, from the deploy file (or the single-machine settings without one):
#   node <name> <kind> <url>
#   route <role|fallback> <node> <model>
# It reads the layout of deploy.example.yaml: routes written as node/model, in block or [..] lists.

# chat roles that need a route; "planner" borrows the judge's routes and "embed" is optional
ROLES="agent extractor twin judge sim_participant"

# setting NAME DEFAULT: from the shell, then .env, then the default
setting() {
    local value="${!1:-}"
    if [ -z "$value" ] && [ -f .env ]; then
        value="$(grep -E "^[[:space:]]*$1=" .env | tail -1 | cut -d= -f2- \
            | sed -e 's/[[:space:]]*#.*$//' -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e 's/^["'\'']//' -e 's/["'\'']$//')"
    fi
    printf '%s\n' "${value:-$2}"
}

DEPLOY_FILE="$(setting ATTACK_AGENT_DEPLOY_FILE deploy.yaml)"

list_models() {
    if [ ! -f "$DEPLOY_FILE" ]; then
        local model role
        model="$(setting ATTACK_AGENT_MODEL_NAME llama3.2:3b)"
        echo "node local ollama $(setting ATTACK_AGENT_OLLAMA_HOST http://localhost:11434)"
        for role in $ROLES; do echo "route $role local $model"; done
        echo "route embed local $(setting ATTACK_AGENT_EMBED_MODEL nomic-embed-text)"
        return
    fi
    awk '
    function value(line, key) {          # the value after "key:" in a block or {..} mapping
        if (!match(line, "(^|[{, ])" key ":[ ]*")) return ""
        line = substr(line, RSTART + RLENGTH)
        sub(/[,} ].*$/, "", line)
        return line
    }
    { sub(/\r$/, ""); sub(/(^|[ \t])#.*$/, ""); gsub(/["\047]/, "") }
    /^[ \t]*$/ { next }
    /^[^ \t-]/ { section = $0; sub(/:.*/, "", section); sub(/^[^:]*:/, ""); role = ""; indent = 0 }
    section == "nodes" {
        match($0, /^ */); depth = RLENGTH
        if (depth == 0) next
        if (!indent) indent = depth
        if (depth == indent) { name = $1; sub(/:.*/, "", name); names[++count] = name }
        if (value($0, "kind") != "") kind[name] = value($0, "kind")
        if (value($0, "url") != "") url[name] = value($0, "url")
    }
    section == "roles" || section == "fallback" {
        if ($0 ~ /node:/) { print "!! write routes as node/model: " $0 > "/dev/stderr"; bad = 1; exit 1 }
        if (section == "roles" && $1 ~ /:$|:\[/) { role = $1; sub(/:.*/, "", role); sub(/^[^:]*:/, "") }
        gsub(/[][,]/, " ")
        for (i = 1; i <= NF; i++) if (index($i, "/")) {
            routes++
            owner[routes] = (section == "fallback") ? "fallback" : role
            route[routes] = $i
        }
    }
    END {
        if (bad) exit 1
        for (i = 1; i <= count; i++) {
            n = names[i]; k = (n in kind) ? kind[n] : "ollama"; known[n] = 1
            u = (n in url) ? url[n] : (k == "ollama" ? "http://localhost:11434" : "-")
            print "node", n, k, u
        }
        for (i = 1; i <= routes; i++) {
            slash = index(route[i], "/"); n = substr(route[i], 1, slash - 1)
            if (n in known) print "route", owner[i], n, substr(route[i], slash + 1)
        }
    }' "$DEPLOY_FILE"
}
