---
name: hindsight-check
description: Before telling the user a coding task is done, check how this session went with Hindsight (tests run, huge edits, pasted secrets, risky commands, vague prompts) and fix what you can. Use when about to finish a task, when the user says "done?", "ship it", "wrap up", or asks for a quick habits check.
---

# Hindsight check before finishing

Hindsight reviews how the developer works with coding agents, offline on this machine. Run this check before you say a
task is done.

1. Call the MCP tool `hindsight_check` (no arguments: the project is this folder). It is instant and offline. If the
   Hindsight MCP server is not connected, skip to step 3 and apply the checklist yourself.
2. Read the **Fix before you finish** list and act on it:
   - *N lines changed and no test run* or *last test run failed*: run the project's tests now and show the result.
     Do not claim done while tests fail.
   - *one turn changed N lines*: list the files you changed with a one-line summary each so the user can review.
   - *pasted a secret*: tell the user which key to rotate; never repeat the secret.
   - *risky command*: say which command and why it was needed.
3. Always finish with: the command that proves the work (tests / build / typecheck) and its result, the files changed
   with one line each, and anything left undone.

Keep the report short. Do not edit files just to change the findings.
