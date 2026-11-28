# FAQ & troubleshooting

**Does my code leave my machine?** Not for reviews, the dashboard, analytics or VS Code. Online features are opt-in:
spoken questions (Gradium gets your question audio and a short answer text), the SMS login (Vonage gets your phone
number), and training your own model (redacted packets go to the teacher and distil labs).

**Which agents are supported?** Claude Code and Codex (their local JSONL logs). Others need a parser in
`hindsight/ingest/`.

**What is a "day"?** One project (the agent's working folder) on one local calendar day (`HINDSIGHT_TIMEZONE`).

**Why is an area shown as "not scored"?** The day had no evidence for it (e.g. no code changed → no verification
score). The rules decide this (`SCORE ONLY`), and the model may not score anything else.

**Why does the model claim it runs in the cloud when I chat with it?** That sentence comes from Qwen's pretraining;
a model cannot know where it runs. It is fine-tuned for reviews only. Check `127.0.0.1:8080` with Wi-Fi off.

**"No review stored yet" in VS Code.** Click ✨ (review today) with the local model running, or run
`hindsight review --project <name>`.

**"Hindsight review failed: no JSON object".** The model's answer was not valid JSON, usually on very long days.
Re-run, or review a smaller day; the retrained model handles long days better.

**"Address already in use" when starting the model.** It is already running on that port; use it, or
`pkill -f mlx_lm.server` first.

**The dashboard asks for a password.** The 2-step lock is on (`hindsight lock status`); `hindsight lock off` disables it.

**The VS Code icon is missing.** Reload the window (Cmd+Shift+P → Developer: Reload Window); right-click the
activity bar and make sure *Hindsight* is ticked; or run *Hindsight: Show today's review*.

**A file write is flagged as a risky command.** Fixed: heredoc bodies (`cat > f <<'EOF' ... EOF`) are no longer
checked as commands. Re-review the day to refresh old findings.

**Can I use a different local model server?** Yes, anything OpenAI-compatible (llama.cpp, vLLM, Ollama's OpenAI
endpoint): set `HINDSIGHT_LOCAL_BASE_URL` and `HINDSIGHT_LOCAL_MODEL`.

**How do I run the tests?** `.venv/bin/python -m pytest -q` and `cd vscode-extension && npm test`.
