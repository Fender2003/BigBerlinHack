---
name: hindsight-rules
description: Turn the developer's recurring mistakes in this project (from Hindsight reviews) into short working agreements in CLAUDE.md or AGENTS.md, so the agent helps them keep better habits. Use when the user asks to "add rules", "update CLAUDE.md from my mistakes", or after a review shows the same problem again.
---

# Agent rules from recurring mistakes

1. Call the MCP tool `hindsight_rules`. It returns rules such as "Before saying a task is done, run `pytest -q` and
   show me the result", each with the principle and on how many days the mistake was seen.
2. Show the list and ask which ones to add. Never write without the user's OK.
3. On OK, run `hindsight rules --project "$(basename "$PWD")" --apply` (add `--only 0 2` for a subset, `--file
   AGENTS.md` for Codex). It writes a marked block and keeps the user's own text.
4. From then on, follow the rules in that block yourself.
