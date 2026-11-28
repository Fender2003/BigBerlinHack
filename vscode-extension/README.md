# Hindsight for VS Code

Adds a **Hindsight** icon to the activity bar. Its **Today** view shows the review of the project you have open:
day score ring, the five dimension scores with the principle behind each one and the verbatim quote that backs it,
plus what to improve and what went well. The status bar shows today's day score.

Everything stays on your machine: the view reads from `hindsight serve` on 127.0.0.1, or runs the local
`hindsight` CLI when the server is not running. **Review today** runs the fine-tuned model locally.

Install:

```bash
npx @vscode/vsce package --allow-missing-repository --skip-license && code --install-extension hindsight-review-0.3.1.vsix
```

Commands: **Hindsight: Show today's review**, **Review today now (local model)**, **Refresh**, **Open dashboard**.
The CLI is found automatically in `.venv/bin/hindsight` of the open folder or `~/BigBerlinHack`; set `hindsight.cliPath` otherwise.
