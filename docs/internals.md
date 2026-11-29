# Engineering deep dive

How Hindsight works inside, end to end: from a line in an agent's log to a score on the dashboard, how the two models
were trained and evaluated, and how the online pieces stay optional. File and function names are given so you can
follow along in the code.

- [1. Reading the logs](#1-reading-the-logs)
- [2. Rule findings](#2-rule-findings)
- [3. Which areas may be scored](#3-which-areas-may-be-scored)
- [4. The evidence packet](#4-the-evidence-packet)
- [5. The reviewer model and the rubric](#5-the-reviewer-model-and-the-rubric)
- [6. The contract check](#6-the-contract-check)
- [7. Scores](#7-scores)
- [8. Storage](#8-storage)
- [9. Training the reviewer](#9-training-the-reviewer)
- [10. Running models on the Mac](#10-running-models-on-the-mac)
- [11. Ask your history: the SQL model](#11-ask-your-history-the-sql-model)
- [12. Evaluation](#12-evaluation)
- [13. VS Code extension](#13-vs-code-extension)
- [14. Dashboard](#14-dashboard)
- [15. Voice (Gradium)](#15-voice-gradium)
- [16. Login (Vonage)](#16-login-vonage)
- [17. Security](#17-security)
- [18. What runs where](#18-what-runs-where)
- [19. MCP server and skills](#19-mcp-server-and-skills)

## 1. Reading the logs

`hindsight/ingest/` reads the JSONL session logs the agents already keep: `~/.claude/projects/*/*.jsonl` (Claude
Code) and `~/.codex/sessions/**/*.jsonl` (Codex). Every read goes through `safe_io` (resolved path must be inside
those folders) and is read-only.

Each log becomes **chats → turns**. A turn is one developer prompt and everything until the next one:

| Field | Source |
|---|---|
| `prompt` | the developer's message (tool results, system reminders and meta entries are skipped) |
| `reply` | the agent's text |
| `commands` | shell commands with exit code; test commands are recognised by name (`pytest`, `npm test`, `go test`, …) |
| `edits` | file edits / writes with added and removed lines; new files are marked `created` |
| `tools` | tools the agent used (plan mode, subagents, …) |
| `images` | screenshots attached to the prompt |

Turns are split by **local calendar day** (`HINDSIGHT_TIMEZONE`) and grouped by **project = the working folder's
name**. One `(project, day)` is the unit that gets reviewed. Note: Claude Code deletes logs older than 30 days by
default (`cleanupPeriodDays`), so older history is not available to any tool.

## 2. Rule findings

`hindsight/signals.py` turns facts into findings without any model. `+` is a good habit, `−` a mistake.

| Area | Finding | Rule |
|---|---|---|
| Prompt craft | + detailed prompt with constraints or acceptance criteria | ≥ 40 words and *should / must / expected / acceptance / edge case / tests for…* |
| | + attached screenshots | images on the prompt |
| | + updated the agent's instructions | edit to `CLAUDE.md`, `AGENTS.md`, `.claude/commands|skills|agents/` |
| | + corrected the agent and explained why | starts with *no / don't / instead / revert…* and contains *because / since / so that* |
| | − vague follow-up | matches *fix it / still broken / try again / same error…* and ≤ 8 words |
| | − repeated the same prompt | normalised text equal to the previous prompt, ≥ 20 chars |
| Design | + asked for a plan, trade-offs or structure | ≥ 15 words with *plan / trade-off / architecture / approach / alternatives…* |
| | + used plan mode | `EnterPlanMode` / `ExitPlanMode` tool calls |
| | + agent asked clarifying questions first | *ask me questions before you build…* |
| | − one turn changed N lines | ≥ 400 lines in one turn |
| Debugging | + shared concrete error output | *Traceback / Error: / Exception / FAILED / exit code…* and ≥ 10 words |
| | − blind fix loop | 3 vague prompts in a row |
| Verification | + test run passed / − test run failed | test command and its exit code |
| | + gave the agent a check to run | *run the tests / make sure the build passes / npm test…* and the agent ran commands |
| | + test-first | a test file edited before the code files in that turn |
| | + asked for an independent review | review subagent, or *review / audit / double-check* after a ≥ 40-line change |
| | − accepted a big change with a bare "ok" | previous turn ≥ 200 lines, reply is *ok / thanks / lgtm / continue…* |
| | − N lines changed and no test run | ≥ 40 lines changed that day, no test command |
| | − last test run of the day failed | |
| Security | − pasted a secret | API-key patterns and `KEY=value` assignments (`redact.py`) |
| | − risky command | `rm -rf`, `git push --force`, `reset --hard`, `chmod 777`, `curl … \| sh`, `DROP TABLE`, `--no-verify`; heredoc bodies (`cat > f <<EOF …`) are not checked |

**Editor signals** (opt-in, `hindsight/editor.py`): when the VS Code extension records views and hand edits, the day
gets *+ opened N of M files the agent changed* (viewed ≥ 5 s, at least half), *− never opened N files the agent
changed* (files with ≥ 50 changed lines never viewed) and *+ edited the agent's code by hand*.

## 3. Which areas may be scored

`applicable_dimensions()` decides per day which areas have enough evidence (`SCORE ONLY`). Everything else must stay
empty, so the model cannot invent a verification score for a day without code.

| Area | Scored when |
|---|---|
| Prompt craft | the day has any prompt |
| Design | ≥ 80 lines changed, a design finding, or ≥ 2 new files |
| Debugging | a failed command, a debugging finding, or *bug / error / fail / broken / crash* in the text |
| Verification | any lines changed |
| Security | a security finding or security topics (auth, token, password, SQL, injection, permission, `eval(`…) |

## 4. The evidence packet

`hindsight/packet.py` builds the reviewer's input (example in [architecture.md](architecture.md#the-evidence-packet)):

1. `SCORE ONLY:` line, then a `PROJECT:` line with chats, turns, lines changed, test runs, failed commands.
2. `FINDINGS (measured, already final)` with chat/turn references.
3. `WORK`: the 12 most important turns (ranked by size of change, failures, tests, findings and prompt length), each
   with the prompt, edits, commands with results, tools and the start of the agent's reply.
4. `ADDED CODE` excerpts.

`redact.py` masks secrets, emails and the home path before anything else sees the text. The packet is capped at
9,000 characters.

## 5. The reviewer model and the rubric

The system prompt (`schema.py: SYSTEM_PROMPT`) is the rubric and also distil labs' task description, so training,
evaluation and local use share one contract. Each area is judged against named principles taken from Anthropic's
Claude Code best practices and general software engineering:

| Area | Principles |
|---|---|
| Prompt craft | Clear and direct · Give context · Acceptance criteria · Examples · Steer with reasons |
| Design | Plan first · Modular design · Small changes · Own the architecture |
| Debugging | Reproduce first · Evidence first · Hypothesis-driven · Root cause |
| Verification | Test-first · Give the agent a check to run · Own the output · Independent review · Finish green |
| Security | No secrets · Least privilege · Validate untrusted input · Safe commands |

Scale 1–5: 3 = competent, 2 = noticeable gaps, 4 = clearly good, 1 and 5 only with strong evidence. Findings are
facts the model must not contradict. Each reason starts with the principle (`"Small changes: …"`) and every score
carries a 3–25-word quote copied from the packet. Output: JSON with `summary`, five `dimensions`, up to two `moments`.

## 6. The contract check

`schema.verify()` runs on every model answer: a score is kept only if its area is in `SCORE ONLY` and its quote
(≥ 12 characters, normalised for case, whitespace and quote marks) occurs in the packet. Anything else is dropped and
counted. So every number on the dashboard points at real evidence.

## 7. Scores

- **Area score**: 1–5 from the model, after the contract check.
- **Day score** = average of the scored areas × 20 (0–100).
- **Project score** = average of the project's day scores.
- **Why this score** (dashboard) = the project's rule findings grouped and counted: the top three `−` and `+`.

## 8. Storage

See [architecture.md › Storage](architecture.md#storage). Reviews are append-only; the latest review per `(project,
day)` wins. Each review records which model wrote it (`hindsight-4b` / `hindsight-2b`). `analytics.sync()` mirrors the
store into ClickHouse (`reviews` and `findings` tables, `data/hindsight.chdb`) whenever it changes.

## 9. Training the reviewer

```
your sessions (80 real days, redacted) ─┐
fictional days (80, DeepSeek-V4.1-Flash) ┴► answer key: DeepSeek-V4-Pro on Nebius ─► 103 train / 56 test
   └► distil labs: GLM-5.3 writes ~1,500 more (validator + 3 mutators) ─► fine-tune Qwen3.5-4B and -2B (LoRA)
```

1. `hindsight packets` builds redacted packets from your own sessions; `hindsight synth` adds fictional days for
   habits your history lacks.
2. `hindsight label` has **DeepSeek-V4-Pro** (Nebius Token Factory) write the answer key; the same contract check
   applies, 95% of its scores were kept. These 103 rows are the **seed**; 56 held-out days are the **test set**.
3. `hindsight export` writes `data/distil-upload/` (train, test, config, job description).
4. **distil labs** (`distil/config.yaml`, `config.4b.yaml`) uses **GLM-5.3** (low thinking) as teacher: it generates
   ~1,500 more examples in the style of the seeds; a validator re-derives each review and rejects rows with
   non-verbatim quotes, scores outside SCORE ONLY, contradictions with findings or reasons without a principle; three
   mutators vary developer quality, the practice shown and day size. Then LoRA fine-tuning (r 64, 2 epochs, lr 2e-4;
   4B with batch 2×8 and memory-optimised training after a CUDA OOM).
5. `scripts/install_tuned.sh` downloads the adapter and converts it for MLX.

Runs and IDs: [distil/RUNS.md](../distil/RUNS.md). Shipped: 4B `349c992f…`, 2B `7167b0c2…`.

## 10. Running models on the Mac

distil labs delivers a PEFT LoRA adapter. On an 8 GB Mac it is not merged into full weights:
`scripts/peft_to_mlx.py` converts it (`lora_a = Aᵀ`, `lora_b = Bᵀ`, `scale = α / r`, verified exact) and
`mlx_lm.server --adapter-path` applies it on top of a pinned 4-bit (8-bit for the 0.8B) base at load time.
Settings: thinking off, temperature 0, `--kv-bits 8 --prompt-cache-size 1` (keeps long days inside memory).

| Model | Port | Memory | Speed |
|---|---|---|---|
| Reviewer 4B (default) | 8080 | ~3 GB | ~40 s per day |
| Reviewer 2B (lite) | 8080 | ~1 GB | ~17 s per day |
| SQL model 0.8B | 8082 | ~1 GB | ~1 s per question |

`local_models.switch()` stops the reviewer and starts the other profile (refused while an evaluation runs). Switch in
the VS Code panel or with `hindsight model 2b|4b`. `hindsight serve` starts the SQL model if it is installed.

## 11. Ask your history: the SQL model

A second student, **Qwen3.5-0.8B**, trained only to write ClickHouse queries over your history (`hindsight/nl2sql.py`).

- **Input**: the task description (schema of `reviews` and `findings`, the 16 finding kinds, date and naming
  conventions) as the system prompt; the user message is `Today: <date>`, `Projects: <names>`, `Question: …`.
- **Data**: 45 hand-written seed pairs and 30 held-out test pairs covering scores, areas, mistakes and habits, tests,
  lines, prompts, trends, weekdays and named or partial project names (`scripts/sql_seeds.py`). Every target query was
  executed on the real history before upload. distil labs' GLM-5.3 generated ~1,000 more (validator + topic / time /
  phrasing mutators); 3 epochs. Config: `distil/sql/`. SLM `0a6c96cc…`.
- **Guard** (`nl2sql.guard`): exactly one `SELECT` (or `WITH … SELECT`) over `reviews` / `findings` / its own CTEs;
  string literals are blanked before checking for INSERT, UPDATE, DELETE, DROP, ALTER, SETTINGS, FORMAT, INTO,
  `system.`, `file()`, `url()`, `s3()`, `remote()` and similar; ≤ 2,000 chars; no comments or second statement.
- **Run**: `analytics.run_select` appends `SETTINGS readonly = 2, max_result_rows = 200, result_overflow_mode =
  'break', max_execution_time = 5`.
- **Answer**: one sentence from the rows (`nl2sql.describe`), a table and the SQL. If the model is off or its query is
  refused or fails, Ask quietly uses the fixed template queries (`history_qa.py`), then the rule-based coach. Every
  step is logged to `logs/ask.jsonl`.
- **Limit**: trained on single-table questions; questions that need a join or a subquery (score on days with a
  secret, above my average) usually fall back.

## 12. Evaluation

**Reviewer**, 56 held-out days, two graders:

- **Our offline check** (`hindsight/evaluate.py`, code, no AI judge): JSON / schema validity, verbatim quotes,
  coverage of the answer key, within 1 point, MAE, and the headline **useful score rate** = answer-key scores
  reproduced, grounded and within 1 point. Partial credit per score.
- **distil labs judge** (GLM-5.3): each day is good or bad as a whole (JSON, SCORE ONLY, verbatim quotes, within 1
  point, principle named).

| | Base 2B | Fine-tuned 2B | Fine-tuned 4B | GLM-5.3 teacher |
|---|---|---|---|---|
| useful score rate | 57% | 75% | **87%** | 89% |
| distil labs judge | 0% (4B base 3.6%) | 50.0% | **71.4%** | 51.8% |

**SQL model**, 30 held-out questions: the model's query is executed on your history and must return the reference
rows (`scripts/eval_sql.py`). Base 0.8B 3.3% → fine-tuned **83.3%**; queries that run 43% → 100%; distil labs judge
3.3% → 80%; ~1 s per question.

## 13. VS Code extension

`vscode-extension/` (`extension.js`, `live.js`, `editor.js`, `digest_view.js`):

- **Panel**: score ring, summary, area bars, top findings, a **2B / 4B toggle**, review now ✨, weekly report 📅,
  agent rules, settings toggles. Data comes from `hindsight serve` or, if that is not running, the CLI.
- **Live nudges** (`live.js`): tails the open folder's session logs every 2 s (only inside the agents' log folders,
  read-only, `O_NOFOLLOW`) and runs the rules incrementally: huge edit (≥ 400 lines in a turn), bare "ok" after
  ≥ 200 lines, 3 vague prompts in a row, repeated prompt, pasted secret, risky command, 150+ lines without a test,
  failed test. Each nudge names its principle and a one-line fix.
- **Auto review** at a set time (default 18:30) with the local reviewer.
- **Editor signals** (opt-in): view and hand-edit events, paths and counts only, written to `~/.hindsight/editor/`.

## 14. Dashboard

`hindsight serve` → `127.0.0.1:8765`, a single page (`hindsight/web/index.html`, no framework, no external
requests). Left sidebar (collapsible, with Docs and GitHub links): **Overview** (project dropdown, score, why this score, score over time, skills
radar, performance calendar, day reports, agent rules), **Insights** (Ask, the five areas with weekly mini charts, recurring mistakes, days
with tests, projects; each ClickHouse query viewable) and **Model evals** (both graders, the SQL model in its own
section). JSON API: [api.md](api.md).

## 15. Voice (Gradium)

- **Speech-to-text, live**: the browser captures the microphone at 24 kHz, converts to 16-bit PCM and posts 250 ms
  chunks to `/api/listen/chunk`; the server holds one WebSocket per question to Gradium's streaming STT
  (`wss://api.gradium.ai/api/speech/asr`, `x-api-key` from `.env`) and returns the words so far, so they appear in the
  box while you speak. A 1.6 s pause or a click ends the question. Limits: 30 s per question, sessions expire after
  60 s, at most 4 open. The key never reaches the browser.
- **Text-to-speech**: Gradium (`/speech/tts`) when online; offline the browser's built-in Mac voice reads the answer.
- Offline, typing works and answers stay local; only speaking a question needs the internet.

## 16. Login (Vonage)

Optional 2-step lock (`hindsight lock on`): password (scrypt, n 2¹⁴, r 8, p 1, salted) then a 6-digit SMS code by
**Vonage Verify v2**. A session is a random 256-bit token in an `HttpOnly; SameSite=Strict` cookie, valid 12 h; only
its SHA-256 is stored (`data/sessions.json`, mode 600), so a server restart keeps you logged in. If Vonage reports a
code still pending (409), the stale request is cancelled and a new code sent. 5 wrong passwords per 10 minutes, 3 code
tries.

## 17. Security

See [SECURITY.md](../SECURITY.md). In short: listeners on 127.0.0.1 only and a Host allow-list (DNS rebinding);
same-origin checks on every POST; CSP with a per-page nonce, `X-Frame-Options: DENY`, `nosniff`, `no-referrer`; all
file I/O through `safe_io` allow-lists; parameterised ClickHouse queries and the guarded read-only path for model SQL;
redaction before any text leaves the machine; pinned dependencies and Hugging Face revisions; bandit, semgrep and
pip-audit clean; Aikido findings fixed.

## 18. What runs where

| Step | Where | Internet |
|---|---|---|
| Reading logs, findings, packets, reviews, scores, dashboard, VS Code, Ask (typed), ClickHouse | your Mac | no |
| Speaking a question / Gradium voice | Gradium | yes, optional |
| First login of each 12 h | Vonage | yes, optional |
| Answer key and synthetic days | Nebius (DeepSeek) | build time only |
| Training data and fine-tuning | distil labs (GLM-5.3) | build time only |
| Downloading base weights and adapters | Hugging Face, distil labs | once |

## 19. MCP server and skills

`hindsight mcp` (`hindsight/mcp_server.py`) implements the Model Context Protocol over stdio with the standard library:
newline-delimited JSON-RPC 2.0; `initialize` (protocol versions 2025-06-18, 2025-03-26, 2024-11-05; capability
`tools`), `tools/list`, `tools/call`, `ping`; notifications get no reply; anything printed by Hindsight goes to stderr
so stdout stays pure protocol. Tool failures are returned as results with `isError: true`, unknown tools / methods as
JSON-RPC errors (−32602 / −32601), bad JSON as −32700.

The project defaults to the agent's working folder (`HINDSIGHT_PROJECT` overrides). `hindsight_check` builds today's
packet with the same rules as the reviewer but without a model; `hindsight_review` calls the local reviewer;
`hindsight_ask` uses the SQL model on its own ClickHouse copy (`~/.hindsight/mcp.chdb`). Skills are plain
`SKILL.md` files (frontmatter `name` + `description`, then steps); `tests/test_core.py` checks both the protocol and
the skills. Details: [mcp-and-skills.md](mcp-and-skills.md).
