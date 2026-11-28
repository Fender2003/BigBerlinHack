# Hindsight: an offline reviewer for your AI coding sessions

Built at Big Berlin Hack 2026, for the **Going Offline** track by distil labs.

Hindsight reads the session logs that Claude Code and Codex already write on your laptop. Once a day, a small fine-tuned
model reviews how *you* worked with the agent: prompt craft, design, debugging, verification and security.
Your code and prompts never leave the machine.

## How it works

```
~/.claude/projects/*.jsonl ┐                                         ┌─> CLI report / dashboard / extension
~/.codex/sessions/**.jsonl ┴─> ingest ─> rule-based findings ─> packet ─> local SLM ─> contract check ─┘
                                (exit codes, tests, risky       (≤9k chars,    (Qwen3.5-2B,  (only allowed dims,
                                 commands, vague prompts)        redacted)      fine-tuned)    verbatim quotes)
```

* **Rule-based findings** are measured facts: test runs passed or failed, risky commands, pasted secrets,
  "fix it" loops. The model never overrides them.
* **The model** scores only the dimensions the day gives material for (`SCORE ONLY`) and must back every score
  with a quote copied **word for word** from the packet. Code drops any score that breaks this, so a small model
  can't invent evidence.
* **Training**: a large teacher on Nebius labels real and synthetic packets. distil labs expands that set with
  synthetic data and fine-tunes the student.

## What it judges

Every score is tied to a named principle, from software engineering and from Anthropic's prompting and Claude Code
guidance ([best practices](https://code.claude.com/docs/en/best-practices),
[common workflows](https://code.claude.com/docs/en/common-workflows),
[Claude Code in Action](https://academy.claude.com/courses/claude-code-in-action)). Each reason starts with the principle,
e.g. *"Root cause: shared the traceback and a hypothesis, then fixed the import order."*

| dimension | principles |
|---|---|
| prompt_craft | Clear and direct · Give context (files, exact errors, screenshots, CLAUDE.md) · Acceptance criteria · Examples · Steer with reasons |
| design | Plan first (plan mode, trade-offs, let the agent ask questions) · Modular design · Small changes · Own the architecture |
| debugging | Reproduce first · Evidence first · Hypothesis-driven · Root cause |
| verification | Test-first · Give the agent a check to run · Own the output (no bare "ok" on big diffs) · Independent review · Finish green |
| security | No secrets · Least privilege · Validate untrusted input · Safe commands |

Rule-based findings feed the model measured facts for these: tests passed/failed, plan mode used, test written before
the code, a check given to the agent, a subagent review, CLAUDE.md updated, screenshots attached, huge single-turn edits,
big diffs accepted with a bare "ok", repeated prompts, pasted secrets, risky commands.

## Results (held-out, measured offline on an 8 GB M1)

56 held-out developer-days (real + synthetic), never seen in training. Answer key: DeepSeek-V4-Pro labels.
Our check is deterministic (no LLM judge): a score is *useful* if the answer key scored that area, the model's quote is
copied verbatim from the day, and the score is within 1 point.

| | Base Qwen3.5-2B (4-bit) | **Fine-tuned Qwen3.5-2B** (distil, 4-bit + LoRA) | GLM-5.3 (cloud teacher) |
|---|---|---|---|
| valid JSON | 95% | **95%** | 100% |
| matches schema | 59% | **91%** | 52-55% |
| quotes copied verbatim | 83% | **92%** | 91-93% |
| answer key's scores covered | 67% | **84%** | 92% |
| within 1 point | 85% | **97%** | 97-99% |
| **useful score rate** | **57%** | **81%** | 89-91% |
| seconds per day (M1, offline) | 22 | **15** | cloud |

distil labs' own LLM judge (GLM-5.3, all-or-nothing per day) on the training run's test set: base **1.9% -> 64.2%**
fine-tuned; the GLM-5.3 teacher scores 50-54% on the current test set. The fine-tuned model above is training #1
(first rubric); the retrain on the principle-based rubric with the hackathon playbook settings is queued on distil
(IDs in [distil/RUNS.md](distil/RUNS.md)) and drops in with `scripts/install_tuned.sh <id>`.

The adapter runs without merging (`scripts/peft_to_mlx.py`): ~1 GB RAM for the 2B, verified exact against a
hand-computed LoRA layer.

## Partner technologies

| Partner | Used for |
|---|---|
| **distil labs** | synthetic data (GLM-5.3, validator, mutators) and fine-tuning the Qwen3.5 student |
| **Gradium** | voice: Listen to any review, ask your history out loud (TTS + STT, verified live) |
| **ClickHouse** (chDB, embedded) | the Insights tab, `hindsight sql`, and spoken history questions, fully offline |
| **Vonage** (Verify v2) | 2-step dashboard login: password + SMS code |
| **Aikido** | security scanning; findings fixed (safe file I/O, SSRF guard, DNS-rebinding guard, pinned deps) |

## Pipeline

```bash
uv venv && uv pip install -e ".[dev]"
cp .env.example .env                       # add NEBIUS_API_KEY (teacher: DeepSeek-V4-Pro on Nebius)

hindsight packets                          # your local sessions -> data/local/packets.jsonl (redacted, git-ignored)
hindsight synth --n 80                     # fictional developer-days -> data/synthetic/packets.jsonl
hindsight label data/local/packets.jsonl data/synthetic/packets.jsonl   # teacher gold labels -> data/labeled.jsonl
hindsight export                           # -> data/distil-upload/{train,test,heldout}.jsonl + config + job description

distil dataset create --data data/distil-upload
distil dataset generate-synthetic-data-train <dataset-id>
distil slm create-from-dataset --dry-run <new-dataset-id>      # check cost first
distil slm create-from-dataset <new-dataset-id>
distil slm metrics <slm-id>                                     # distil's own teacher vs base vs tuned comparison
distil slm download --destination models/hindsight <slm-id>
```

## Running offline on a Mac

```bash
uv pip install --python .venv/bin/python mlx-lm
# base model for the "before" numbers (4-bit, ~1.3 GB)
.venv/bin/python -c "from huggingface_hub import snapshot_download as s; s('mlx-community/Qwen3.5-2B-4bit', local_dir='models/base-mlx')"
# fine-tuned model: download the distil LoRA adapter and convert it to MLX (no merge: fits an 8 GB Mac)
scripts/install_tuned.sh <slm-id> hindsight 2b
scripts/serve_local.sh base                                              # 127.0.0.1:8081
ADAPTER=models/hindsight-adapter scripts/serve_local.sh tuned           # 127.0.0.1:8080, ~1-2 GB RAM
```

Turn the Wi-Fi off, then:

```bash
hindsight review                           # latest project-day, fully offline (saved to data/reviews.jsonl)
hindsight review --last 10                 # review the 10 most recent project-days
hindsight eval --name base-2b      --base-url http://127.0.0.1:8081/v1
hindsight eval --name hindsight-2b --base-url http://127.0.0.1:8080/v1
hindsight compare runs/base-2b.json runs/hindsight-2b.json
hindsight serve                            # dashboard on http://127.0.0.1:8765
```

`hindsight eval` measures everything offline and without an LLM judge: valid JSON, schema, quotes found word for
word, coverage of the teacher's scores, agreement within 1 point, MAE, and latency.

## Dashboard and VS Code extension

`hindsight serve` is a single-file dashboard served by the Python standard library on 127.0.0.1: no CDN, no external
requests. It shows:

* **Days**: per project, the overall score per day, and each day's review: summary, five dimension scores with reasons
  and the verbatim quote behind each one, strengths/risks, and the rule-based findings.
* **Trends**: per-dimension averages across all projects, whether each is improving, and the latest risks.
* **Base vs fine-tuned**: every `runs/*.json` eval side by side, plus per-example grounded scores.

Reviews come from `data/reviews.jsonl` (local model). Until you have run the local model, your own days' teacher labels
from `data/labeled.jsonl` are shown and marked "teacher label".

[`vscode-extension/`](vscode-extension/) puts today's score in the status bar and today's review in a sidebar view, nudges you
**live** while you work with the agent (big unreviewed edits, "fix it" loops, pasted secrets, risky commands, no tests yet),
and, if you opt in, records which of the agent's changes you actually opened so reviews can judge ownership.
It reads from `hindsight serve` or falls back to `hindsight today`.

## Closing the loop: agent rules, weekly digest, auto review (all offline)

- **Agent rules** (`hindsight rules`, dashboard card, VS Code **🧭 Rules**): your recurring mistakes become working
  agreements in the project's `CLAUDE.md` / `AGENTS.md`, e.g. *"Before saying a task is done, run `uv run pytest -q`
  and show me the result."* Written only on confirmation, into a marked block; your own text is never touched.
- **Weekly digest** (`hindsight digest`, Trends tab, VS Code **📅 Week**, once-a-week notification): last 7 days vs the
  7 before: score trend, where you are lacking (weakest area, what slipped, most repeated mistake with its fix,
  testing habit), where you improved, best day, and one measurable goal for next week. 🔊 Listen reads it aloud.
- **Auto end-of-day review** (VS Code switch, `hindsight.autoReviewTime`, default 18:30): reviews today's agent work in
  the open project with the local model and shows your day score and what to focus on.

## 2-step dashboard lock (Vonage Verify)

The dashboard shows your prompts and habits, so it can be locked behind two factors:

1. **Trigger:** opening the dashboard (or any `/api/*` call) without a valid session redirects to `/login`.
2. **Password:** checked against a salted scrypt hash in `data/auth.json` (mode 600, git-ignored); 5 failures per 10 minutes max.
3. **Delivery:** the server asks the [Vonage Verify API v2](https://developer.vonage.com/en/api/verify.v2) to send a 6-digit code by SMS.
4. **Verification:** the code you type is checked with Vonage (3 tries, 5-minute window).
5. **Result:** access granted (12-hour `HttpOnly; SameSite=Strict` session cookie) or denied. Fails closed if Vonage is unreachable.

```bash
# .env: VONAGE_API_KEY=... VONAGE_API_SECRET=...   (dashboard.nexmo.com)
hindsight lock setup        # password + phone, turns the lock on
hindsight lock off          # local recovery (you already have the files at your terminal)
```

The lock is opt-in: it needs internet for the SMS, while everything else in Hindsight works offline.

## Insights with ClickHouse (chDB)

Every review, score and rule finding is mirrored into an embedded ClickHouse database (`data/hindsight.chdb`, via
[chDB](https://clickhouse.com/chdb): in-process, no server, works offline). The dashboard's **Insights** tab runs the
SQL behind your recurring mistakes, best weekday, weekly score trend, testing habit and a project leaderboard; each card
shows its query. Ask your own questions from the terminal (read-only, parameterised, no SQL built from data):

```bash
hindsight sql "SELECT kind, count() AS times FROM findings WHERE positive = 0 GROUP BY kind ORDER BY times DESC LIMIT 5"
hindsight sql "SELECT toDayOfWeek(day) AS dow, round(avg(day_score)) FROM reviews GROUP BY dow ORDER BY dow"
```

## Talk to your history (Gradium + ClickHouse)

Open **🎙 Ask Hindsight** on the dashboard and ask out loud: *"What's my most common mistake this month?"*,
*"Is my security getting better?"*, *"Which project am I best at?"*, *"How often did I run tests last week?"*.
Gradium turns speech into text; Hindsight maps the question to one of a set of fixed, parameterised **ClickHouse (chDB)**
queries over every stored review (time window, project, area); the answer is spoken back by Gradium and the SQL is shown
under it. Questions about today's review or what to focus on are answered by the rule-based coach. No model involved.

## Voice (Gradium)

Click **🔊 Listen** on any day report (dashboard or VS Code) to hear it, or open **🎙 Ask Hindsight** and ask
"how did I do today?", "what should I focus on?", "how is my security?". Answers come straight from your stored
reviews (`hindsight/coach.py`, no model call). Speech runs through [Gradium](https://gradium.ai) (TTS + STT via the
local server, so the key never reaches the browser) when `GRADIUM_API_KEY` is set in `.env`; without it, Listen uses the
Mac's built-in offline voice and you can type questions.

## Security

See [SECURITY.md](SECURITY.md): local-only server with a DNS-rebinding guard and strict CSP, redaction before any model
sees text, pinned dependencies and model revisions. `semgrep` (python, javascript, secrets, security-audit), `bandit` and
`pip-audit` report 0 issues.

## Layout

| path | what |
|---|---|
| `hindsight/ingest/` | Claude Code and Codex log parsers, grouping into (project, day) |
| `hindsight/signals.py` | rule-based findings and which dimensions apply |
| `hindsight/packet.py` | the redacted evidence packet (model input) |
| `hindsight/schema.py` | system prompt, JSON schema, contract check |
| `hindsight/dataset.py` | synthetic packets, teacher labels, distil labs export |
| `hindsight/evaluate.py` | held-out metrics |
| `hindsight/store.py`, `server.py`, `web/` | review store and the offline dashboard |
| `vscode-extension/` | status bar + side panel with today's review |
| `hindsight/voice.py`, `coach.py` | Gradium voice and the spoken Q&A |
| `hindsight/analytics.py` | chDB (embedded ClickHouse) store, Insights SQL, `hindsight sql` |
| `distil/` | `config.yaml` and `job_description.json` for distil labs |

## Status and things only you can do

Done so far (rubric v2): 160 labeled packets (80 of your real days + 80 fictional), distil seed dataset uploaded, synthetic train
data generating (IDs in [distil/RUNS.md](distil/RUNS.md)), base Qwen3.5-2B (4-bit MLX) evaluated locally on the held-out set.

Only you can:

- [ ] Top up distil credits if you want the bigger GLM-5.3 teacher for synthgen (~$68 for 2k rows; we used GLM-5.3-flash, ~$13 for 3k).
- [ ] Install the VS Code extension: open `vscode-extension/` in VS Code and press F5, or package it with `npx @vscode/vsce package`.
- [ ] For the demo: turn Wi-Fi off, run `scripts/serve_local.sh tuned` and `hindsight serve`, and show `hindsight review` + the dashboard.
- [ ] Look through a few of your own days in the dashboard and check that the reviews feel fair (`data/labeled.jsonl` holds the teacher's).
