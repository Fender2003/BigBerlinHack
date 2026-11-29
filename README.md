# Hindsight

A private, offline reviewer of **how you work with AI coding agents**. It reads the Claude Code and Codex session logs
on your machine and scores each project-day on five areas (prompt craft, design, debugging, verification, security),
every score backed by a quote from the session. The judge is a small model fine-tuned with **distil labs** that runs
on your laptop; a second fine-tuned model answers questions about your history in SQL.

You use it in two places, and **both run entirely locally** (models, data and servers on `127.0.0.1`, no cloud, works
with Wi-Fi off):

- **Dashboard** (`hindsight serve` → http://127.0.0.1:8765): scores and why, performance calendar, day reports, Ask
  your history, model evals.
- **VS Code extension**: today's review in the side panel, live nudges while you work, the 2B / 4B model toggle, and
  one-click setup of the MCP server and skills for your agent.

Built at Big Berlin Hack 2026 (distil labs *Going Offline* track).
**Docs:** https://fender2003.github.io/Hindsight_docs/ · **the story (animated):**
https://fender2003.github.io/Hindsight_docs/landing/ · engineering deep dive:
[docs/internals.md](docs/internals.md)

## Results

**Reviewer**: 56 held-out developer-days; answer key by DeepSeek-V4-Pro.

| | Base Qwen3.5 | Fine-tuned 2B | **Fine-tuned 4B** | GLM-5.3 (cloud teacher) |
|---|---|---|---|---|
| distil labs judge (day passes only if the whole review is right) | 0% (2B) · 3.6% (4B) | 50.0% | **71.4%** | 51.8% |
| useful score rate (our code check: grounded, within 1 point) | 57% (2B) | 75% | **87%** | 89% |
| seconds per day, M1 8 GB, offline | 22 | 18 | 40 | cloud |

**SQL model** (Ask your history), Qwen3.5-0.8B, 30 held-out questions, query executed on the history:
**3.3% → 83.3%** correct (distil labs judge 3.3% → 80%), ~1 s per question.

Metric definitions: [docs/model.md](docs/model.md#evaluation). Every training run and ID: [distil/RUNS.md](distil/RUNS.md).

## Quick start

Requirements: macOS on Apple silicon (8 GB RAM is enough), Python 3.12, [uv](https://docs.astral.sh/uv/), Node 20
(VS Code extension), the [distil labs CLI](https://docs.distillabs.ai) (`distil`), Claude Code and/or Codex sessions on
this machine.

```bash
git clone https://github.com/Fender2003/BigBerlinHack.git && cd BigBerlinHack
uv venv --python 3.12 && uv pip install -e ".[dev,analytics,voice,local]"
cp .env.example .env            # keys are only needed for the optional online parts (see docs/configuration.md)
```

**Models** (once, online). Each command downloads our published adapter from the
[models-v1 release](https://github.com/Fender2003/BigBerlinHack/releases/tag/models-v1), checks its SHA-256 and fetches
the pinned base from Hugging Face. No distil labs account needed. (Licence: distil labs R&D licence, non-commercial;
see `LICENSE` in each archive.)

```bash
scripts/install_tuned.sh --release hindsight-4b   # reviewer, default (~155 MB + 4B base)
scripts/install_tuned.sh --release hindsight-2b   # reviewer, lite
scripts/install_tuned.sh --release sql-0.8b       # SQL model for Ask your history
```

**Run** (works with Wi-Fi off):

```bash
.venv/bin/hindsight model 4b                        # reviewer on 127.0.0.1:8080 (or 2b)
.venv/bin/hindsight review --project <folder-name>  # review that project's latest day
.venv/bin/hindsight serve                           # dashboard http://127.0.0.1:8765 (+ SQL model on :8082)
code --install-extension vscode-extension/hindsight-review-0.9.0.vsix
scripts/install_mcp.sh && scripts/install_skills.sh # optional: MCP server + skills for Claude Code / Codex
```

## What it looks like

Screens from a running setup, so you don't have to clone to see it. All local: the dashboard on 127.0.0.1, the models
on this Mac.

**Dashboard: score and why.** Project score, *Why this score* (top mistakes and good habits from the rule findings,
plus one next step), score over time and the five skills.

<img src="docs/img/overview.jpg" alt="Dashboard overview: project score, why this score, score over time, skills radar">

<table>
<tr>
<td width="50%"><b>Day report.</b> Each finding with its principle and a quote from the session.<br><br><img src="docs/img/day-report.jpg" alt="Day report with principles and quotes"></td>
<td width="50%"><b>Performance calendar and day reports.</b> One square per day, green good, red weak.<br><br><img src="docs/img/calendar.jpg" alt="Performance calendar and day reports"></td>
</tr>
<tr>
<td><b>Model evals.</b> distil labs judge 3.6% → 71.4% (4B), our code check, base vs fine-tuned.<br><br><img src="docs/img/evals.jpg" alt="Model evals: useful score rate and distil labs judge"></td>
<td><b>Offline check and the SQL model.</b> Per-metric bars; the 0.8B SQL model 3.3% → 83.3%.<br><br><img src="docs/img/evals-sql.jpg" alt="Offline check bars and SQL model evals"></td>
</tr>
<tr>
<td><b>Ask your history.</b> Spoken or typed; a fine-tuned 0.8B writes ClickHouse SQL, answered from your own data.<br><br><img src="docs/img/ask.jpg" alt="Ask your history answer with the SQL model badge"></td>
<td><b>Everything on 127.0.0.1, Wi-Fi off.</b> <code>scripts/watch_local.sh</code> showing the reviewer and SQL model calls.<br><br><img src="docs/img/ask-terminal.jpg" alt="Terminal: Wi-Fi off, local model servers and calls"></td>
</tr>
<tr>
<td><b>VS Code panel, offline.</b> Today's review for the open project next to the local model calls.<br><br><img src="docs/img/vscode-offline.jpg" alt="VS Code panel with the local terminal"></td>
<td><b>Live nudge.</b> A pasted API key is flagged while you work.<br><br><img src="docs/img/vscode-nudge.jpg" alt="No secrets nudge in VS Code"></td>
</tr>
<tr>
<td><b>Panel settings and "Use in your agent".</b> 2B / 4B toggle, nudges, auto review, MCP and skills status.<br><br><img src="docs/img/vscode-agent.jpg" alt="VS Code panel settings and agent integration" width="70%"></td>
<td><b>In your agent (MCP).</b> Claude runs <code>hindsight_check</code> before finishing, then runs the tests.<br><br><img src="docs/img/mcp.jpg" alt="Claude Code calling hindsight_check"><br><br><b>Agent rules.</b> Recurring mistakes become rules in CLAUDE.md.<br><br><img src="docs/img/agent-rules.jpg" alt="Agent rules from recurring mistakes"></td>
</tr>
<tr>
<td><b>2-step login.</b> Password, then an SMS code by Vonage Verify.<br><br><img src="docs/img/login.jpg" alt="Login with Vonage 2-step verification" width="70%"></td>
<td><b>Security.</b> Issues found by Aikido, all resolved.<br><br><img src="docs/img/aikido.jpg" alt="Aikido issues list, resolved"></td>
</tr>
</table>

## Reproduce the results

### 1. Check our models on the public test days

`data/samples/heldout-synthetic.jsonl` holds the 28 synthetic held-out days with their answer key (the other 28 of
our 56 test days are our private sessions). With the released models installed:

```bash
scripts/serve_local.sh base &                                     # untrained 2B on :8081
.venv/bin/hindsight eval --heldout data/samples/heldout-synthetic.jsonl --name pub-base-2b --base-url http://127.0.0.1:8081/v1
.venv/bin/hindsight model 4b && .venv/bin/hindsight eval --heldout data/samples/heldout-synthetic.jsonl --name pub-4b
.venv/bin/hindsight model 2b && .venv/bin/hindsight eval --heldout data/samples/heldout-synthetic.jsonl --name pub-2b
```

Expected on these 28 days (`data/samples/heldout-synthetic.results.json`):

| | Base 2B | Fine-tuned 2B | Fine-tuned 4B | GLM-5.3 teacher |
|---|---|---|---|---|
| useful score rate | 69% | 82% | 86% | 89% |
| valid review (schema) | 50% | 93% | 96% | 36% |

The SQL model's 30 test questions (`scripts/sql_seeds.py`) run against your own history; see step 4.

### 2. Data

To train your own models, the data is built from **your own** sessions (so numbers will differ from ours; the
pipeline is identical).

```bash
hindsight packets                                     # your sessions -> redacted day packets
hindsight synth --n 80                                # fictional days (needs NEBIUS_API_KEY)
hindsight label data/local/packets.jsonl data/synthetic/packets.jsonl   # answer key: DeepSeek-V4-Pro on Nebius
hindsight export                                      # data/distil-upload/{train,test,heldout}.jsonl + config
.venv/bin/python scripts/sql_seeds.py                 # SQL model: 45 seed / 30 test pairs, each query executed first
```

### 3. Train with distil labs

```bash
# reviewer (configs: distil/config.yaml = 2B, distil/config.4b.yaml = 4B)
distil dataset create --data data/distil-upload
distil dataset generate-synthetic-data-train --config distil/config.yaml <dataset-id>
distil slm create-from-dataset --config distil/config.yaml    <synthetic-dataset-id>
distil slm create-from-dataset --config distil/config.4b.yaml <synthetic-dataset-id>

# SQL model (config: distil/sql/config.yaml)
distil dataset create --data data/sql-upload
distil dataset generate-synthetic-data-train --config data/sql-upload/config.yaml <dataset-id>
distil slm create-from-dataset --config data/sql-upload/config.yaml <synthetic-dataset-id>

distil slm metrics <slm-id>                           # distil labs judge: base vs fine-tuned
```

Then install each model with `scripts/install_tuned.sh <slm-id> <name> 4b|2b|sql` (downloads from your distil labs
account and converts the adapter for MLX).

### 4. Evaluate on the Mac

```bash
# reviewer: base vs fine-tuned on the held-out days -> runs/<name>.json
scripts/serve_local.sh base &                                                    # base 2B on :8081
.venv/bin/hindsight eval --name base-2b      --base-url http://127.0.0.1:8081/v1
.venv/bin/hindsight model 4b && .venv/bin/hindsight eval --name hindsight-4b --base-url http://127.0.0.1:8080/v1
.venv/bin/hindsight model 2b && .venv/bin/hindsight eval --name hindsight-2b --base-url http://127.0.0.1:8080/v1
.venv/bin/hindsight compare runs/base-2b.json runs/hindsight-4b.json
.venv/bin/hindsight distil-metrics --slm <slm-id>                                 # store distil's judge for the dashboard

# SQL model: execution match on the 30 held-out questions -> runs/sql/<name>.json
MODEL=models/base-mlx-0.8b PORT=8082 scripts/serve_local.sh tuned &              # base 0.8B
.venv/bin/python scripts/eval_sql.py --name sql-base-0.8b
scripts/serve_local.sh sql &                                                     # fine-tuned 0.8B
.venv/bin/python scripts/eval_sql.py --name sql-tuned-0.8b
```

Evaluations are resumable (one saved line per day). Results appear on the dashboard under **Model evals**.

### 5. Tests

```bash
.venv/bin/python -m pytest -q          # 29 tests
cd vscode-extension && npm test
```

## Repository layout

| Path | What |
|---|---|
| `hindsight/` | Python package: log parsing, rule findings, packet, rubric + contract check, store, dashboard server, ClickHouse, SQL model guard, voice, login, MCP server |
| `hindsight/web/` | the dashboard (single HTML file) |
| `distil/` | distil labs configs and job descriptions (reviewer and `sql/`), run log |
| `scripts/` | model install / conversion / serving, SQL seeds and eval, installers, docs site builder |
| `skills/` | Agent Skills for Claude Code / Codex |
| `vscode-extension/` | VS Code extension (source + packaged `.vsix`) |
| `docs/` | documentation (published at the docs link above) |
| `tests/` | test suite |

MIT license. Model weights follow their own licenses (Qwen3.5: Apache 2.0).
