# CLI reference

Run as `.venv/bin/hindsight <command>` (or `hindsight` with the venv active). `--help` on any command lists options.

## Everyday use (offline)

| Command | What it does |
|---|---|
| `days [--last N]` | list recent project-days found in your logs |
| `review [--project P] [--day YYYY-MM-DD] [--last N] [--all] [--json] [--no-save] [--show-packet] [--base-url URL] [--model M]` | review with the local model (default `127.0.0.1:8080`) and save to the store |
| `mcp` | run the MCP server over stdio for Claude Code / Codex / Cursor ([mcp-and-skills.md](mcp-and-skills.md)) |
| `model [2b\|4b\|status] [--json]` | show the local reviewer or switch it: fine-tuned 4B (best) / 2B (lite), restarts `127.0.0.1:8080` |
| `today [--project P]` | today's stored review for a project, as JSON (no model) |
| `serve [--host 127.0.0.1] [--port 8765]` | the local dashboard and its API |
| `digest [--projects a,b] [--json]` | weekly report (Markdown, or JSON with all detail) |
| `rules [--project P] [--file CLAUDE.md\|AGENTS.md] [--apply] [--only i j] [--json]` | suggested agent rules; `--apply` writes them |
| `ask "QUESTION" [--json]` | ask your history (ClickHouse or coach) |
| `sql "SELECT ..."` | read-only ClickHouse SQL over tables `reviews` and `findings` |
| `lock setup\|on\|off\|status [--phone +49...]` | 2-step dashboard login (Vonage) |
| `speak "TEXT" --out file.wav` | Gradium text-to-speech (online, optional) |

## Data and training

| Command | What it does |
|---|---|
| `packets [--out] [--providers claude,codex] [--min-turns 2]` | build redacted packets from your sessions |
| `synth [--n 80] [--seed 7] [--workers 4]` | fictional developer-days via the synth model |
| `label INPUT... [--out data/labeled.jsonl] [--workers 4]` | answer-key labels from the teacher, contract-checked |
| `export [--input] [--out data/distil-upload] [--test-frac 0.35]` | distil labs upload folder + `heldout.jsonl` |
| `job-description` | regenerate `distil/job_description.json` from the code contract |

## Evaluation

| Command | What it does |
|---|---|
| `eval --name N [--base-url URL] [--model M] [--teacher] [--limit K] [--workers W]` | run a model on held-out days → `runs/N.json` |
| `score-file PREDICTIONS --name N` | score a distil predictions file with the same metrics |
| `compare RUN.json...` | side-by-side metrics table |
| `distil-metrics [--slm ID...] [--teacher ID...] [--label] [--test-set]` | save distil labs' judge scores → `runs/distil.json` |

## Scripts

| Script | What it does |
|---|---|
| `scripts/install_tuned.sh --release hindsight-4b\|hindsight-2b\|sql-0.8b` | download our published adapter (SHA-256 checked) and its pinned base |
| `scripts/install_tuned.sh <slm-id> [name] [2b\|4b\|sql]` | download a distil SLM, convert its adapter for MLX, fetch its pinned base |
| `scripts/install_mcp.sh [--print]` | register `hindsight mcp` with Claude Code and Codex (or print the config) |
| `scripts/install_skills.sh [--project DIR] [--codex]` | install the six skills into `~/.claude/skills` (or a project, or Codex) |
| `scripts/watch_local.sh` | live terminal view: Wi-Fi state, model servers on 127.0.0.1, every reviewer / SQL model call with the generated SQL |
| `scripts/serve_local.sh sql` | the Ask-your-history SQL model on `:8082` (`hindsight serve` starts it; `--no-sql-model` to skip) |
| `scripts/eval_sql.py --name N [--base-url URL]` | execution-match eval of a SQL model on the 30 held-out questions → `runs/sql/N.json` |
| `scripts/serve_local.sh base\|tuned` | serve the base (`:8081`) or fine-tuned (`:8080`, `ADAPTER=`/`MODEL=`/`PORT=`) model |
| `scripts/peft_to_mlx.py ADAPTER_DIR OUT_DIR` | PEFT LoRA → MLX adapter |
| `scripts/merge_adapter.py --base --adapter --out` | full merge (needs more RAM) |
| `scripts/review_nebius.sh [review args]` | review online with DeepSeek on Nebius (testing only) |
