# Hindsight

**A private, offline coach for how you work with AI coding agents.**

Hindsight reads the session logs that Claude Code and Codex already keep on your laptop and, once a day, reviews *how you*
worked with the agent: your prompts, your design decisions, how you debugged, whether you verified the result, and whether
you stayed safe. Every score comes with the engineering principle behind it and a quote copied word for word from your
session. The reviewer is a small model fine-tuned with **distil labs** that runs **on your Mac, with no internet**:
your prompts and code never leave the machine.

Built at **Big Berlin Hack 2026** for the distil labs *Going Offline* track.

| | |
|---|---|
| 📖 **Docs** | **[https://fender2003.github.io/Hindsight_docs/](https://fender2003.github.io/Hindsight_docs/)** (same content as [docs/](docs/README.md)), incl. the [engineering deep dive](docs/internals.md) |
| 🎬 **Demo script** | [DEMO.md](DEMO.md) |
| 🔐 **Security** | [SECURITY.md](SECURITY.md) |
| 🧪 **Training runs** | [distil/RUNS.md](distil/RUNS.md) |

---

## Why

Most developers now write code *with* an agent, and nobody reviews how well they direct it. Vague "fix it" loops,
400-line edits accepted with "ok", API keys pasted into prompts, no tests: these habits cost hours and cause incidents,
and they are invisible because they live in chat logs. Sending those logs to a cloud LLM for review is not an option
for most people: they contain proprietary code and secrets.

Hindsight makes the review local: rules measure the hard facts, a fine-tuned Qwen3.5 (4B, or 2B on small machines) judges the rest, and code checks
that the model only ever cites evidence that is really there.

## What you get

- **Daily review per project**: a day score (0-100) and five areas scored 1-5 (prompt craft, design, debugging,
  verification, security), each with the principle it is judged on (e.g. *Small changes*, *Evidence first*) and a
  verbatim quote. [More](docs/features.md#daily-review)
- **VS Code panel**: today's review for the open project, **live nudges** while you work (huge edits, "fix it" loops,
  pasted keys, risky commands, no tests), an **automatic end-of-day review**, and an opt-in signal for whether you
  actually opened the files the agent changed. [More](docs/features.md#vs-code-extension)
- **Dashboard** (local, `127.0.0.1`): project score and *why* (top mistakes and good habits), score over time, skills
  radar, a GitHub-style performance calendar (green good, red bad), day reports, ClickHouse **Insights** with Ask, base-vs-fine-tuned evaluation. [More](docs/features.md#dashboard)
- **Agent rules**: turns your recurring mistakes into instructions in the project's `CLAUDE.md` / `AGENTS.md`, so the
  agent helps you keep the habit. [More](docs/features.md#agent-rules)
- **Weekly report** (VS Code): where you are lacking, where you improved, one measurable goal. [More](docs/features.md#weekly-report)
- **Ask your history**: speak or type any question ("which project did I break the most commands in?"); a fine-tuned
  0.8B model writes the ClickHouse query, it runs read-only on your history, and Gradium speaks the answer. [More](docs/features.md#ask-your-history)
- **In your coding agent**: an MCP server (`hindsight mcp`) with six tools (check today's habits before finishing,
  latest review, review now, ask your history, agent rules, principles) and six skills for Claude Code / Codex.
  [More](docs/mcp-and-skills.md)
- **2-step lock** for the dashboard with Vonage Verify (password + SMS code). [More](docs/features.md#2-step-lock)

## Results

56 held-out developer-days, never seen in training; answer key written by DeepSeek-V4-Pro.
[Method](docs/model.md#evaluation)

**distil labs judge** (their platform's LLM-as-a-judge, GLM-5.3; a day passes only if the whole review is right):

| | Base | Fine-tuned |
|---|---|---|
| **Qwen3.5-4B** (best, default) | 3.6% | **71.4%**, above its own GLM-5.3 teacher (51.8%) |
| **Qwen3.5-2B** (lite) | 0% | **50.0%**, on par with the teacher |

**Our offline check** (code, no AI judge; a score is *useful* when the answer key scored that area, the quote is
verbatim in the day, and the score is within 1 point):

| | Base 2B | Fine-tuned 2B | **Fine-tuned 4B** | GLM-5.3 (cloud teacher) |
|---|---|---|---|---|
| **useful score rate** | 57% | 75% | **87%** | 89% |
| quotes copied verbatim | 83% | 91% | 90% | 91% |
| within 1 point of the answer key | 85% | 94% | **99%** | 97% |
| valid review (matches schema) | 59% | 93% | **98%** | 52% |
| seconds per day, M1 8 GB, offline | 22 | 18 | 40 | cloud |

Both students are installed; switch in the VS Code panel (2B / 4B toggle) or with `hindsight model 2b|4b`.
The 4B (~3 GB RAM) is the default; the 2B (~1 GB, twice as fast) is the lite option.

**Ask your history** has its own fine-tuned model: Qwen3.5-0.8B writes a ClickHouse query for any question about
your days. 30 held-out questions, answered correctly (the query runs and returns the right rows): **3.3% → 83.3%**;
distil labs judge 3.3% → 80%; ~1 s per question. [Details](docs/model.md#ask-your-history-the-sql-model)

Runs and IDs: [distil/RUNS.md](distil/RUNS.md).

## Quick start

Requirements: macOS on Apple silicon (8 GB RAM is enough), Python 3.12, [uv](https://docs.astral.sh/uv/), and Claude
Code and/or Codex sessions on this machine.

```bash
git clone https://github.com/Fender2003/BigBerlinHack.git && cd BigBerlinHack
uv venv && uv pip install -e ".[dev,analytics,voice,local]"      # core + ClickHouse (chDB) + MLX
cp .env.example .env                                       # optional keys: see docs/configuration
```

Get the models (one time, needs internet), then everything runs offline:

```bash
# fine-tuned adapters from distil labs (needs `distil auth`), converted for MLX; also fetches the pinned 4-bit base
scripts/install_tuned.sh 349c992f-4302-416d-9401-bc18f86ad8cc hindsight-4b 4b
scripts/install_tuned.sh 7167b0c2-8ec4-4f2a-9111-e0187700fd8e hindsight-2b 2b   # optional lite model
scripts/install_tuned.sh 0a6c96cc-6f56-42df-922c-17e53e9a7a3c sql-0.8b sql      # SQL model for Ask your history
```

```bash
.venv/bin/hindsight model 4b                                     # start the fine-tuned 4B on 127.0.0.1:8080 (or 2b)
.venv/bin/hindsight review                                       # review your latest project-day
.venv/bin/hindsight serve                                        # dashboard on http://127.0.0.1:8765
```

VS Code: `code --install-extension vscode-extension/hindsight-review-0.8.1.vsix`, then click the eye icon.
Full walkthrough: [docs/getting-started.md](docs/getting-started.md).

## How it works

```
 ~/.claude/projects/*.jsonl ┐   parse    ┌ rule-based findings (exit codes, tests, risky commands, secrets, plan mode, ...)
 ~/.codex/sessions/**.jsonl ┴─────────►──┤ redacted day packet (<= 9k chars)
                                         └──────────────┐
                                                        ▼
                  fine-tuned Qwen3.5-4B / 2B on the Mac (MLX + LoRA, 127.0.0.1:8080)
                                                        │  JSON: scores, principle-named reasons, quotes
                                                        ▼
                  contract check: only allowed areas, every quote verbatim, else dropped
                                                        ▼
        review store ──► VS Code panel · dashboard · ClickHouse Insights · agent rules · weekly report · Ask
```

Details: [docs/architecture.md](docs/architecture.md) and the [engineering deep dive](docs/internals.md). Training
and evaluation: [docs/model.md](docs/model.md).

## Built with

| Partner / tool | Used for | Docs |
|---|---|---|
| **distil labs** | synthetic training data (GLM-5.3 teacher, validator, mutators) and fine-tuning Qwen3.5-4B / -2B (reviewer) and -0.8B (SQL) | [integrations](docs/integrations.md#distil-labs) |
| **Gradium** | voice for *Ask your history*: speech-to-text and text-to-speech | [integrations](docs/integrations.md#gradium) |
| **ClickHouse** (chDB, embedded) | Insights, `hindsight sql`, and the SQL model's queries for Ask, offline | [integrations](docs/integrations.md#clickhouse-chdb) |
| **Vonage** Verify v2 | 2-step dashboard login (password + SMS code) | [integrations](docs/integrations.md#vonage-verify) |
| **Aikido** | security scanning of the repo; findings fixed | [integrations](docs/integrations.md#aikido) |
| Nebius Token Factory | DeepSeek-V4-Pro as the labelling teacher (answer key), build time only | [integrations](docs/integrations.md#nebius-token-factory) |
| MLX / mlx-lm | local inference on Apple silicon, LoRA applied at load time | [integrations](docs/integrations.md#mlx) |
| Qwen3.5-4B / 2B | the student models (switchable) | [model](docs/model.md) |

## Repository layout

| Path | What |
|---|---|
| `hindsight/ingest/` | Claude Code and Codex log parsers, grouping into (project, day) |
| `hindsight/signals.py`, `packet.py`, `redact.py` | rule-based findings, the redacted evidence packet |
| `hindsight/schema.py` | the rubric (system prompt), JSON schema, contract check |
| `hindsight/llm.py`, `evaluate.py`, `dataset.py` | model clients, held-out metrics, data generation and distil export |
| `hindsight/server.py`, `web/` | local dashboard and its JSON API |
| `hindsight/analytics.py`, `nl2sql.py`, `history_qa.py` | ClickHouse (chDB) store, Insights, the SQL model's guard, Ask fallbacks |
| `hindsight/voice.py`, `auth.py`, `local_models.py` | Gradium voice (live STT relay), Vonage 2-step lock, 2B/4B switch |
| `hindsight/agent_rules.py`, `digest.py`, `coach.py`, `editor.py` | agent rules, weekly report, coach answers, editor signals |
| `hindsight/safe_io.py` | the one checked path for every file read/write |
| `vscode-extension/` | VS Code panel, live nudges, editor signals, weekly report view |
| `hindsight/mcp_server.py`, `skills/` | MCP server for coding agents, Agent Skills (`scripts/install_mcp.sh`, `install_skills.sh`) |
| `distil/` | distil labs config, job description, run log |
| `scripts/` | model install (`install_tuned.sh`, `peft_to_mlx.py`), serving, SQL seeds and eval, `watch_local.sh` |
| `tests/` | 28 tests (`.venv/bin/python -m pytest -q`) + `vscode-extension/test` |

## License

MIT for the code in this repository. Model weights follow their own licenses (Qwen3.5, distil labs output).
