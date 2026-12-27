#!/usr/bin/env bash
# Run the Handwriting Studio MCP server over stdio.
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
cd "$ROOT"

if [[ ! -x .venv/bin/python ]]; then
  cat >&2 <<'EOF'
Virtual environment not found. Run first:
  bash scripts/linux_setup.sh
EOF
  exit 1
fi

exec .venv/bin/python mcp_server.py "$@"
