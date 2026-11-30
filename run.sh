#!/usr/bin/env bash
# Single entry point for the Attack Agent: bash run.sh <command> [args]
set -e
cd "$(dirname "$0")"

usage() {
    cat <<'EOF'
Usage: bash run.sh <command> [args]

Run the agent
  chat                      One session in the terminal (developer CLI)
  serve                     API + web UI on :8000 (prints the admin token)
  web                       Web UI dev server (start 'serve' first)

Set up machines
  install                   One machine: install Ollama, pull ATTACK_AGENT_MODEL_NAME
                            (default llama3.2:3b), used by every role without deploy.yaml
  node <model>...           Several machines: run on each model machine to expose Ollama
                            on the network and pull the models you list (as in deploy.yaml)
  monitor --server <url> --token <token> --name <name>
                            Report this machine's stats to the dashboard

Research and development
  eval [options]            Synthetic-persona sessions ('eval --help' for options)
  analysis <report> [args]  accuracy | calibration | twin_match | ablations
  test [pytest args]        Run the tests
  lint                      Run ruff
  docs [dev|build|preview]  Documentation site (default: dev, on :4321)

  help                      Show this message
EOF
}

die() {
    echo "run.sh: $1" >&2
    echo "Try 'bash run.sh help'." >&2
    exit 2
}

no_args() {
    [ "$2" -eq 0 ] || die "'$1' takes no arguments"
}

cmd="${1:-help}"
[ $# -gt 0 ] && shift

case "$cmd" in
    chat)    no_args "$cmd" $#; exec bash scripts/run_agent.sh ;;
    serve)   no_args "$cmd" $#; exec bash scripts/serve.sh ;;
    web)     no_args "$cmd" $#; exec bash scripts/run_web_dev.sh ;;
    install) no_args "$cmd" $#; exec bash scripts/install_ollama.sh ;;
    node)
        [ $# -gt 0 ] || die "'node' needs at least one model, e.g. node gemma3:4b"
        exec bash scripts/node_ollama.sh "$@"
        ;;
    monitor) exec uv run scripts/node_monitor.py "$@" ;;
    eval)    exec uv run attack-agent-eval "$@" ;;
    analysis)
        report="${1:-}"
        case "$report" in
            accuracy|calibration|twin_match|ablations) shift ;;
            *) die "'analysis' needs one of: accuracy, calibration, twin_match, ablations" ;;
        esac
        exec uv run --extra analysis python -m "analysis.$report" "$@"
        ;;
    test)    exec uv run pytest "$@" ;;
    lint)    no_args "$cmd" $#; exec uv run ruff check src tests analysis scripts ;;
    docs)
        [ $# -le 1 ] || die "'docs' takes at most one argument: dev, build or preview"
        case "${1:-dev}" in
            dev|build|preview) exec bash scripts/docs.sh "${1:-dev}" ;;
            *) die "'docs' takes dev, build or preview" ;;
        esac
        ;;
    help|-h|--help) usage ;;
    *)       die "unknown command '$cmd'" ;;
esac
