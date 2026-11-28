# Hindsight for VS Code

Adds a **Hindsight** icon to the activity bar. Its **Today** view shows the review of the project you have open:
day score ring, the five dimension scores with the principle behind each one and the verbatim quote that backs it,
plus what to improve and what went well. The status bar shows today's day score.

Everything stays on your machine: the view reads from `hindsight serve` on 127.0.0.1, or runs the local
`hindsight` CLI when the server is not running. **Review today** runs the fine-tuned model locally.

Install:

```bash
npx @vscode/vsce package --allow-missing-repository --skip-license && code --install-extension hindsight-review-0.7.1.vsix
```

**Live nudges (on by default).** While you work, the extension follows your Claude Code / Codex session logs for the
open folder and applies Hindsight's rules the moment something happens: a 400-line edit in one turn, a big change accepted
with a bare "ok", the third vague "fix it", a pasted API key, a risky command, 150 lines without a test run, a failing
test. Each nudge names its principle; **Why?** explains it, **Mute 1h** silences it. Offline, no model.
Setting `hindsight.liveNudges`, command **Hindsight: Toggle live nudges**.

**Editor signals (opt-in).** With `hindsight.trackEditor` on (command **Hindsight: Toggle editor signals**), the extension
logs which files you open and for how long, which you edit by hand, and the editor's error count, only paths and counts,
to `~/.hindsight/editor/`. Reviews then know whether you actually opened what the agent changed
("never opened 2 file(s) the agent changed (auth.py, …)", "edited the agent's code by hand in 3 file(s)").

**Agent rules, weekly digest, auto review.** 🧭 Rules turns your recurring mistakes into CLAUDE.md / AGENTS.md
rules (pick, confirm, written into a marked block). 📅 Week opens the weekly digest (also offered once a week).
The **Auto review** switch reviews today's work with the local model at `hindsight.autoReviewTime` (default 18:30).

Commands: **Hindsight: Show today's review**, **Review today now (local model)**, **Refresh**, **Open dashboard**.
The CLI is found automatically in `.venv/bin/hindsight` of the open folder or `~/BigBerlinHack`; set `hindsight.cliPath` otherwise.
