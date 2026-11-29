#!/usr/bin/env bash
# Install the Hindsight skills (skills/*/SKILL.md) for Claude Code and/or Codex.
#   scripts/install_skills.sh                 # user-wide: ~/.claude/skills  (all your projects)
#   scripts/install_skills.sh --project DIR   # one project: DIR/.claude/skills (commit it to share with your team)
#   scripts/install_skills.sh --codex         # also ~/.codex/skills (Codex versions with skills support)
# Re-running updates them. Only the Hindsight skill folders are touched.
set -euo pipefail
cd "$(dirname "$0")/.."
targets=("$HOME/.claude/skills")
while [ $# -gt 0 ]; do
  case "$1" in
    --project) targets=("$2/.claude/skills"); shift 2 ;;
    --codex) targets+=("$HOME/.codex/skills"); shift ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac
done
for t in "${targets[@]}"; do
  mkdir -p "$t"
  for s in skills/*/; do
    name=$(basename "$s"); rm -rf "${t:?}/$name"; cp -R "$s" "$t/$name"
  done
  echo "installed $(ls -d skills/*/ | wc -l | tr -d ' ') skills into $t"
done
