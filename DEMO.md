# Demo script (~2:05)

About 300 spoken words at a relaxed pace. **Bold** = what to say, *italic* = what to do on screen.

## Before you hit record

- [ ] Wi-Fi **on** (voice and the login need it); Vonage login done; dashboard open on **Overview**, project
      **BigBerlinHack**, sidebar open, light or dark theme, browser zoom so the score + "Why this score" fit on screen.
- [ ] Reviewer on **2B** (faster on camera; ~20 s): VS Code panel toggle, or `hindsight model 2b`.
- [ ] A terminal with `scripts/watch_local.sh` running, sized to sit next to VS Code.
- [ ] VS Code open on this repo with the Hindsight panel visible.
- [ ] A fresh Claude Code session in this repo (so it has the Hindsight MCP server + skills).
- [ ] A fake key ready to paste, e.g. `API_KEY=sk-live-1234567890abcdef1234`.
- [ ] Do not show real keys, the `.env` file, or your phone number.
- Speed up the ~20 s model wait in editing (2-4x), keep the terminal lines visible.

## Voice lines for the edited clips (`scripts/edit_demo.py`)

Each line fits its clip at a normal pace (~2.6 words per second). Record one file per line into `demo/voice/`.

| File | Clip | Say |
|---|---|---|
| `01-problem.m4a` | 18 s (your face) | "This year, companies like Uber reportedly burned through their AI budget in the first quarters. I think it's irresponsible token use: vague 'fix it' loops, 4,000-line edits nobody reviews, sloppy prompts. Every token spent on slop is wasted." |
| `02-idea.m4a` | 14 s (login → score) | "The fix isn't fewer agents, it's better habits. So we built Hindsight. It's private: the dashboard even sits behind a password and a Vonage SMS code." |
| `03-what.m4a` | 16 s (why · calendar · day report) | "It reads every conversation with Claude Code and Codex, on your laptop: 22 rule checks, plus a fine-tuned model judging 22 principles with your own quotes. All of it rolls up into five scores, and tells you why." |
| `04-models.m4a` | 15 s (model evals) | "We fine-tuned that judge with distil labs: DeepSeek wrote the answer key, GLM generated 1,500 examples, and we trained Qwen 3.5 at 4B and 2B. distil's judge: 3.6% to 71%, beating the cloud teacher." |
| `05-local.m4a` | 20 s (nudge · reviewer · score) | "Everything runs on 127.0.0.1. While I work, it nudges me: I pasted an API key, and it caught it. Then it reviews my day with the local model, no cloud, and my score updates." |
| `06-ask.m4a` | 16 s (Ask) | "A second model, just 0.8B, turns questions into SQL for ClickHouse, embedded on my laptop, with Gradium's real-time voice. It went from 3% to 83% correct." |
| `07-agent.m4a` | 23 s (MCP · rules · Aikido) | "It also lives inside your agent, as an MCP server and skills: before Claude says done, it runs a Hindsight check, sees no tests ran, and runs them itself. Recurring mistakes become rules in CLAUDE.md, and Aikido helped us find and fix every security issue." |
| `08-close.m4a` | 8 s (landing) | "Hindsight: better habits, fewer wasted tokens, and it never leaves your laptop." |

Replace `demo/clips/01-problem.mp4` with your face-cam clip (any size; same name, `.mp4` or `.mov`), then
`.venv/bin/python scripts/demo_video.py build`.

## Recording in pieces (video first, voice after)

Record **silent** clips, one per scene, then the voice lines while watching each clip, then join them:

| Clip file (`demo/clips/`) | Target | Voice file (`demo/voice/`) |
|---|---|---|
| `01-problem.mov` | ~22 s | `01-problem.m4a` |
| `02-idea.mov` | ~13 s | `02-idea.m4a` |
| `03-what.mov` | ~20 s | `03-what.m4a` |
| `04-models.mov` | ~18 s | `04-models.m4a` |
| `05-offline.mov` | ~17 s (speed up the model wait) | `05-offline.m4a` |
| `06-ask.mov` | ~17 s | `06-ask.m4a` |
| `07-agent.mov` | ~13 s | `07-agent.m4a` |
| `08-close.mov` | ~5 s | `08-close.m4a` |

1. Record each clip (OpenScreen, or the built-in recorder: **Cmd+Shift+5** → *Record Selected Portion*). Mic off.
   In scene 6 you speak to the app: keep the mic off and just show the words appearing; say the line later.
2. `.venv/bin/python scripts/demo_video.py times` shows each clip's length = how long each voice line may be.
3. Record each voice line while the clip plays (QuickTime → *New Audio Recording*, or Voice Memos), save as above.
   One file per line makes retakes easy.
4. `.venv/bin/python scripts/demo_video.py build` → `demo/hindsight-demo.mp4` (1920x1080, 30 fps, levelled audio).
   Voice longer than its clip holds the last frame; add `--fit` to speed a clip up or slow it down (max 2x) to match
   its line instead. Check the printed total is about 2:05.

## Script

| Time | Say | Do |
|---|---|---|
| **0:00–0:22** Problem | **"This year a lot of companies blew their whole AI budget in the first or second quarter, Uber being one of the reported ones. I think the reason is simple: irresponsible token use. Vague 'fix it' loops, 4,000-line edits nobody reviews, sloppy prompts. Every token spent on slop is wasted time and money."** | Talking head, or the dashboard Overview in the background. (Only say "Uber" if you have a source you can point to; otherwise say "big tech companies".) |
| **0:22–0:35** Idea | **"The fix isn't fewer agents, it's better habits: the basics of software and prompt engineering, done every time. But habits need feedback. So we built Hindsight."** | Dashboard **Overview**: point at the **project score** ring. |
| **0:35–0:55** What it does | **"Hindsight reads every conversation you have with Claude Code and Codex, right on your laptop. Each day goes through 22 rule-based checks: test runs and exit codes, pasted secrets, risky commands, edit sizes, vague or repeated prompts. Then a fine-tuned model judges it against 22 engineering principles, quoting your own words, and code rejects any score without real evidence. All of that rolls up into five scores, and tells you why: here, huge edits and no tests are holding me back."** | Overview: hover the radar (5 areas), then the **Why this score** card (red "Holding it back", green "Going well"). Optional: open a **day report** for a second to show a principle + quote. |
| **0:55–1:13** Models | **"We fine-tuned that judge with distil labs: DeepSeek wrote the answer key, GLM-5.3 generated about 1,500 training examples, and we trained Qwen 3.5 at 4B and 2B. On held-out days, distil's judge went from 3.6% to 71%, beating the cloud teacher itself."** | Sidebar → **Model evals**: the two distil tiles (3.6% → 71.4%, 0% → 50%), then the bar chart. |
| **1:13–1:30** Live, offline | **"Watch: Wi-Fi off. I'll review today in VS Code. Every call goes to a model on 127.0.0.1, nothing leaves the machine. And while I work, it nudges me: I just pasted an API key, and it caught it."** | Turn **Wi-Fi off** (menu bar). Terminal shows listeners on 127.0.0.1. VS Code → **✨ Review today**; `[Reviewer]` lines appear. Paste the fake key into Claude Code → the **No secrets** nudge pops up. Turn Wi-Fi back on. |
| **1:30–1:47** Side model | **"There's a second fine-tuned model, just 0.8B, that turns questions into SQL for ClickHouse, embedded on my laptop. I can just ask."** *(speak:)* **"Which project did I break the most commands in?"** **"Gradium's real-time voice transcribes me as I talk and reads the answer back. That model went from 3% to 83% correct."** | **Insights** → click the mic, speak; words appear as you talk; answer + small table; the **🧠 SQL model** badge; open **SQL** for a second. |
| **1:47–2:00** Everywhere else | **"It also lives inside your agent: an MCP server and skills, so before Claude says 'done', it checks my habits and runs the tests itself. Recurring mistakes become rules in CLAUDE.md, the dashboard is locked with Vonage 2FA, and Aikido keeps the repo at zero issues."** | Claude Code: type *"wrap up"* → `hindsight_check` result; then quick cuts: **Agent rules** card, the login page (no number visible), Aikido "0 issues". |
| **2:00–2:05** Close | **"Hindsight: better habits, fewer wasted tokens, and it never leaves your laptop."** | Click the **Hindsight logo** → the landing page with Kevin the potato on screen. |

## If something goes wrong on camera

- Review is slow: cut to the result, or show `hindsight_today` in Claude Code instead.
- Voice fails: type the question (Ask works offline), say "or just type it".
- A nudge doesn't fire: paste the key into a new prompt; the secret rule fires on the prompt text.

## Q&A backup

- **Why small models?** Reviews contain proprietary code; a 2-4B model on the laptop keeps it private and costs nothing per call.
- **Is it just an LLM wrapper?** No: 22 deterministic rule checks (exit codes, test runs, secrets, risky commands, edit
  sizes, prompt patterns; 3 more from the editor) decide what can be scored and are facts the model must not
  contradict; a fine-tuned local model judges 22 named principles; a contract check drops any score whose quote is not
  verbatim in the session. Details: docs/internals.md.
- **How is it measured?** 56 held-out days; distil's LLM judge (all-or-nothing per day) plus our code check (grounded quote, within 1 point): fine-tuned 4B 87% vs teacher 89%.
- **What didn't work?** GLM generation at 4 parallel requests (12 h, cancelled); the first 4B run hit CUDA OOM, retried with a smaller batch; the SQL model can't do joins (falls back to fixed queries).
