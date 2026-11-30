#!/usr/bin/env bash
# Documentation site (VitePress, in docs/). Usage: docs.sh [dev|build|preview]
#   dev      live preview at http://localhost:4321/attack-agent/ (default)
#   build    build into docs/.vitepress/dist; fails on broken links
#   preview  serve the built site
set -e
cd "$(dirname "$0")/../docs"
action="${1:-dev}"
case "$action" in
    dev|build|preview) ;;
    *) echo "docs.sh: unknown action '$action' (use dev, build or preview)" >&2; exit 2 ;;
esac
command -v bun >/dev/null || { echo "docs.sh: needs Bun (https://bun.sh)" >&2; exit 1; }
bun install --frozen-lockfile 2>/dev/null || bun install
exec bun run "$action"
