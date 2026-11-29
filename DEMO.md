# 2-minute demo

1. **Problem (15 s).** Everyone codes with agents now; nobody reviews *how* they work with them. Your prompts and code
   can't leave the laptop. Hindsight reviews your own Claude Code / Codex sessions, offline.
2. **Live, Wi-Fi off (40 s).** Keep a terminal with `scripts/watch_local.sh` visible (Wi-Fi state, servers on
   127.0.0.1 only, every model call as it happens). Turn Wi-Fi off. In VS Code, the Hindsight panel: today's score, the five areas with the
   principle and the verbatim quote behind each. Click ✨ (review now): the fine-tuned 4B on the Mac reviews today.
   Status bar `4B` → switch to the 2B lite model. Paste a fake `API_KEY=` into the agent and show the live nudge fire.
3. **The numbers (30 s).** Dashboard → *Base vs fine-tuned*: distil labs judge 4B 3.6% -> 71.4%, above its own GLM-5.3
   cloud teacher (51.8%); 2B 0% -> 50%. Our code-only check: 87% useful scores (teacher 89%), 99% within one point,
   quotes verbatim.
4. **What it does with that (25 s).** Agent rules: one click writes "run `pytest -q` before saying done" into
   CLAUDE.md. Weekly report. Ask out loud (Gradium + ClickHouse): "Is my security getting better?" -> spoken answer.
5. **Trust (10 s).** Dashboard behind Vonage 2FA; Aikido findings fixed; nothing leaves the machine except opt-in
   voice/SMS.

Backup talking points (Q&A): worked: hackathon playbook settings (validator + mutators, 32 parallel requests), the
principle-based rubric, a 4B fitting on an 8 GB Mac via a LoRA adapter on the 4-bit base. Didn't: GLM-5.3 generation
at 4 parallel requests (12 h for 2.5k rows), cancelled; the first 4B run hit CUDA OOM and was retried with a smaller
batch.
