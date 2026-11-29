# Architecture

```
            ┌──────────────────────────── on your Mac (works with Wi-Fi off) ─────────────────────────────────┐
 Claude Code│ ~/.claude/projects/*.jsonl ┐                                                                     │
 Codex      │ ~/.codex/sessions/**.jsonl ┴► ingest ► (project, day) ► rule findings ► packet ► reviewer model   │
            │                                │                         + editor signals  ≤9k chars  4B or 2B  │
            │                                │                                                   MLX :8080  │
            │                                ▼                                     contract check ◄─┘          │
            │                     VS Code live nudges                    review store (data/reviews.jsonl)   │
            │                                                                       │                         │
            │      ┌───────────────┬────────────────┬──────────────────┬────────────┴──────┐                 │
            │      ▼               ▼                ▼                  ▼                   ▼                 │
            │ VS Code panel   dashboard      ClickHouse (chDB) ◄── SQL model 0.8B     agent rules           │
            │ (2B/4B toggle)  127.0.0.1:8765  Insights · Ask       MLX :8082           → CLAUDE.md          │
            └──────────────────────┬───────────────────┬────────────────────────────────────────────────────┘
                                   │ opt-in, redacted  │
                     Gradium (voice, streamed)    Vonage (SMS login, once per 12 h)
 build time only: Nebius (DeepSeek answer key) · distil labs (synthetic data + fine-tuning) · Hugging Face (base weights)
```

Three local processes: the **reviewer** (`mlx_lm.server`, fine-tuned Qwen3.5-4B or -2B, `127.0.0.1:8080`), the **SQL
model** (fine-tuned Qwen3.5-0.8B, `127.0.0.1:8082`) and the **dashboard server** (`hindsight serve`,
`127.0.0.1:8765`). The VS Code extension talks to the dashboard server or, if it is not running, to the CLI.
Everything listens on 127.0.0.1 only. `scripts/watch_local.sh` shows the listeners and every model call live.

The full engineering walkthrough (every rule, threshold, formula, file and request) is in
[internals.md](internals.md).

## Components

| Component | Module | Role |
|---|---|---|
| Ingest | `hindsight/ingest/claude_code.py`, `codex.py`, `__init__.py` | parse each agent's JSONL log into chats → turns (prompt, agent reply, commands with exit codes, edits with added lines, tools, images); split by local day; project = working-folder name |
| Rule findings | `hindsight/signals.py` | deterministic findings (+ good habit / − mistake) and which areas may be scored (`SCORE ONLY`) |
| Editor signals | `hindsight/editor.py` + `vscode-extension/editor.js` | opt-in: files you opened, edited by hand, editor errors → extra findings |
| Packet | `hindsight/packet.py`, `redact.py` | the reviewer's input: stats line, findings, top 12 turns, code excerpts; secrets, emails, home path masked; ≤ 9,000 chars |
| Contract | `hindsight/schema.py` | the rubric (system prompt), JSON schema, `verify()` drops scores outside SCORE ONLY or without a verbatim quote |
| Model clients | `hindsight/llm.py` | OpenAI-compatible client for the local reviewer and the build-time teachers |
| Model switch | `hindsight/local_models.py` | 2B / 4B profiles, which one is serving, restart on switch, starts the SQL model |
| Store | `hindsight/store.py` | `data/reviews.jsonl` (latest per key wins; records which model wrote it), settings, eval runs |
| Server | `hindsight/server.py`, `web/` | stdlib HTTP server, JSON API, single-page dashboard, login |
| Analytics | `hindsight/analytics.py` | chDB tables, Insights queries, read-only runner for model-written SQL |
| Ask | `hindsight/nl2sql.py`, `history_qa.py`, `coach.py` | SQL model → guard → ClickHouse; fallback fixed queries; then rule-based coach |
| Voice | `hindsight/voice.py` | Gradium TTS and streaming STT relayed by the server |
| Login | `hindsight/auth.py` | password (scrypt) + Vonage Verify SMS code; sessions survive restarts |
| Agent rules / weekly | `agent_rules.py`, `digest.py` | CLAUDE.md / AGENTS.md rules; weekly report (VS Code) |
| Safe I/O | `safe_io.py` | every file read/write: resolved path inside allowed folders |
| MCP server | `hindsight/mcp_server.py` | `hindsight mcp`: stdio JSON-RPC tools for coding agents ([mcp-and-skills.md](mcp-and-skills.md)) |
| Skills | `skills/*/SKILL.md` | Agent Skills for Claude Code / Codex, installed by `scripts/install_skills.sh` |
| VS Code | `vscode-extension/` | panel with 2B/4B toggle, live coach (`live.js`), editor signals, weekly report view |

## The evidence packet

```
SCORE ONLY: prompt_craft, debugging, verification
PROJECT: shop-api | DAY: 2026-11-28 | chats: 2 | turns: 14 | lines changed: 380 | test runs: 3 | failed commands: 2

FINDINGS (measured, already final):
- [-] verification: last test run of the day failed
- [+] debugging: shared concrete error output with the agent (chat A T3)

WORK:
Chat A (claude, 9 turns):
  [A3] DEV: "login returns 500: KeyError 'email' in auth.py line 42"
    EDITS: auth.py +12/-3
    RAN: pytest -q -> FAILED | 1 failed, 11 passed
    AGENT: "The handler read request.json['email'] before validating ..."
ADDED CODE (excerpts):
--- auth.py
  ...
```

Turns are ranked by size of change, failures, tests, flagged findings and prompt length; the top 12 are shown.

## Model output and the contract

```json
{"summary": "...", "dimensions": {
  "prompt_craft": {"score": 4, "reason": "Acceptance criteria: ...", "quote": "..."},
  "design": {"score": null, "reason": "", "quote": ""}, "...": "..."},
 "moments": [{"kind": "risk", "note": "...", "quote": "..."}]}
```

`verify()` keeps a score only if the area is in SCORE ONLY and the quote (≥ 12 characters, normalised for case,
whitespace and quote marks) appears in the packet. Dropped scores are counted (`stats`) and reported.

## Ask your history

```
question ─► SQL model (0.8B, :8082) ─► guard ─► ClickHouse, read-only ─► sentence + table + SQL
                 │ off / refused / query error
                 └─► fixed template query (history_qa.py) ─► else rule-based coach
```

The model gets the schema, the finding kinds and the date conventions as its instructions, plus today's date, your
project names and the question. Its SQL only runs if `nl2sql.guard()` accepts it (one SELECT over `reviews` /
`findings`; no writes, other tables, table functions or SETTINGS) and ClickHouse runs it with `readonly = 2`, 200 rows,
5 s. Every step is logged to `logs/ask.jsonl`. Voice: the page streams 250 ms PCM chunks to the server, which relays
them to Gradium's streaming speech-to-text and returns the words so far.

## Storage

| File | Content |
|---|---|
| `data/reviews.jsonl` | reviews (key, project, day, model e.g. `hindsight-4b`, judgment, stats, findings, day_stats) |
| `data/labeled.jsonl` | answer-key labels for your own days (shown until the local model has reviewed them) |
| `data/hindsight.chdb/` | ClickHouse tables `reviews` and `findings`, mirrored from the store |
| `data/settings.json` | chosen projects, chosen reviewer (2b / 4b) |
| `data/auth.json` | 2-step lock: scrypt password hash, phone, on/off (mode 600) |
| `data/sessions.json` | SHA-256 of live login tokens + expiry (mode 600) |
| `runs/*.json`, `runs/sql/*.json` | evaluation runs; `distil.json` files hold distil labs judge scores |
| `logs/ask.jsonl` | every Ask: question, model SQL, guard verdict, rows, error, seconds |
| `~/.hindsight/editor/` | opt-in editor signals |

Everything under `data/`, `runs/`, `models/` and `logs/` is git-ignored.

## Live nudges

`vscode-extension/live.js` tails the open folder's session logs every 2 s (only files that resolve inside
`~/.claude/projects` or `~/.codex/sessions`, opened read-only with `O_NOFOLLOW`), replays existing content silently to
build context, and runs the same rules incrementally per session. Heredoc bodies are ignored when checking commands.
