# 5-minute demo

1. **Problem (30 s).** Everyone codes with agents now; nobody reviews *how* they work with them. Your prompts and code
   can't leave the laptop. Hindsight reviews your own Claude Code / Codex sessions, offline.
2. **Live, Wi-Fi off (90 s).** Turn Wi-Fi off. In VS Code, the Hindsight panel: today's score, the five areas with the
   principle and the verbatim quote behind each. Click ✨ (review now) on the toolbar: the fine-tuned 2B on the Mac
   reviews today in ~15 s. Trigger a live nudge (e.g. paste a fake `API_KEY=` into the agent) and show it fire.
3. **The numbers (60 s).** Dashboard → *Base vs fine-tuned*: useful score rate 57% -> 81% (GLM-5.3 cloud: ~90%),
   faster than base; distil judge 1.9% -> 64%. 1.5 GB model vs a cloud LLM.
4. **What it does with that (60 s).** Insights (ClickHouse): recurring mistakes, best weekday. Agent rules: one click
   writes "run `pytest -q` before saying done" into CLAUDE.md. Weekly digest. Ask out loud (Gradium):
   "Is my security getting better?" -> spoken answer + the SQL.
5. **Trust (30 s).** Dashboard behind Vonage 2FA; Aikido scan clean; nothing leaves the machine except opt-in voice/SMS.
6. **One iteration that worked / one that didn't (30 s).** Worked: hackathon playbook settings (validator + mutators,
   32 parallel requests) and the principle-based rubric. Didn't: GLM-5.3 generation at 4 parallel requests (12 h for
   2.5k rows), cancelled within the refund window.
