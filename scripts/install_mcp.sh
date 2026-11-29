#!/usr/bin/env bash
# Register Hindsight's MCP server with your coding agents (stdio; runs `hindsight mcp` from this checkout).
#   scripts/install_mcp.sh            # Claude Code (user scope) + Codex (~/.codex/config.toml)
#   scripts/install_mcp.sh --print    # only print the commands / config, change nothing
set -euo pipefail
cd "$(dirname "$0")/.."
bin="$PWD/.venv/bin/hindsight"
[ -x "$bin" ] || { echo "missing $bin: run 'uv venv && uv pip install -e .' first"; exit 1; }
codex_block="[mcp_servers.hindsight]
command = \"$bin\"
args = [\"mcp\"]"
if [ "${1:-}" = "--print" ]; then
  echo "Claude Code:  claude mcp add --scope user hindsight -- $bin mcp"
  echo; echo "Codex (~/.codex/config.toml):"; echo "$codex_block"
  echo; echo "Cursor / other clients (mcp.json):"
  echo "{\"mcpServers\": {\"hindsight\": {\"command\": \"$bin\", \"args\": [\"mcp\"]}}}"
  exit 0
fi
if command -v claude >/dev/null; then
  claude mcp remove --scope user hindsight >/dev/null 2>&1 || true
  claude mcp add --scope user hindsight -- "$bin" mcp && echo "Claude Code: added (claude mcp list)"
else
  echo "Claude Code CLI not found; skip (see --print)"
fi
cfg="$HOME/.codex/config.toml"
if [ -d "$HOME/.codex" ]; then
  if grep -q '^\[mcp_servers.hindsight\]' "$cfg" 2>/dev/null; then echo "Codex: already configured in $cfg"
  else printf '\n%s\n' "$codex_block" >> "$cfg" && echo "Codex: added to $cfg"; fi
fi
