# Hindsight VS Code extension

Shows today's Hindsight review (scores, reasons, verbatim quotes, moments) in a side panel and the average score in
the status bar. It only talks to `127.0.0.1` (the `hindsight serve` dashboard) or runs the local `hindsight` CLI.

Try it without packaging: open this folder in VS Code and press F5 (Extension Development Host), or

```bash
npx @vscode/vsce package && code --install-extension hindsight-review-0.1.0.vsix
```

Commands: **Hindsight: Show today's review**, **Hindsight: Review today now (local model)**, **Hindsight: Open dashboard**.
Set `hindsight.cliPath` to e.g. `~/BigBerlinHack/.venv/bin/hindsight` if `hindsight` is not on your PATH.
