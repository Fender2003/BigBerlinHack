# Architecture

```
            ┌──────────────── on your Mac (offline) ─────────────────────────────────────────────────┐
 Claude Code│ ~/.claude/projects/*.jsonl ┐                                                           │
 Codex      │ ~/.codex/sessions/**.jsonl ┴► ingest ► (project, day) ► signals ► packet ► local model  │
            │                                   │                    findings  ≤9k chars  (MLX, :8080)│
            │                                   │                                           │        │
            │                                   │                          contract check ◄─┘        │
            │                                   ▼                                 │                  │
            │                        VS Code live nudges              review store (data/*.jsonl)   │
            │                                                                     │                  │
            │        ┌──────────────┬───────────────┬─────────────┬───────────────┼───────────┐      │
            │        ▼              ▼               ▼             ▼               ▼           ▼      │
            │   VS Code panel   dashboard     ClickHouse (chDB) agent rules  weekly report   coach    │
            │                  (127.0.0.1)   Insights / Ask   → CLAUDE.md                            │
            └──────────────────────┬──────────────────┬──────────────────────────────────────────────┘
                                   │ opt-in, redacted │
                         Gradium (voice)       Vonage (SMS login)
 build time only: Nebius (teacher labels) · distil labs (synthetic data + fine-tuning) · Hugging Face (base weights)
```

## Components

| Component | Module | Role |
|---|---|---|
| Ingest | `hindsight/ingest/claude_code.py`, `codex.py`, `__init__.py` | parse each agent's JSONL log into chats → turns (prompt, agent reply, commands with exit codes, edits with added lines, tools used, images); split by local day and group by project (= working folder name) |
| Signals | `hindsight/signals.py` | deterministic findings and which areas apply (`SCORE ONLY`) |
| Editor signals | `hindsight/editor.py` + `vscode-extension/editor.js` | opt-in view/edit/diagnostics events joined with agent edits |
| Packet | `hindsight/packet.py`, `redact.py` | the model input: stats line, findings, the 12 most important turns, code excerpts; secrets, emails and home paths masked; ≤ 9,000 chars |
| Contract | `hindsight/schema.py` | the rubric (system prompt), JSON schema, `verify()` drops scores outside SCORE ONLY or with non-verbatim quotes |
| Model clients | `hindsight/llm.py` | OpenAI-compatible client for the local model and the teacher |
| Store | `hindsight/store.py` | `data/reviews.jsonl` (append-only, latest per key wins), settings, eval runs |
| Server | `hindsight/server.py`, `web/` | stdlib HTTP server on 127.0.0.1, JSON API + single-page dashboard |
| Analytics | `hindsight/analytics.py`, `history_qa.py` | chDB tables, Insights queries, question → query |
| Coach / digest / rules | `coach.py`, `digest.py`, `agent_rules.py` | rule-based answers, weekly report, CLAUDE.md rules |
| Voice / auth | `voice.py`, `auth.py` | Gradium TTS/STT, Vonage Verify 2-step lock |
| Safe I/O | `safe_io.py` | every file read/write: resolved path inside allowed folders, expected type |
| VS Code | `vscode-extension/` | panel, live coach (`live.js`), editor signals, weekly report view |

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

## Storage

| File | Content |
|---|---|
| `data/reviews.jsonl` | local-model reviews (key, project, day, model, judgment, stats, findings, day_stats) |
| `data/labeled.jsonl` | teacher labels for your own days (shown until the local model has reviewed them) |
| `data/hindsight.chdb/` | ClickHouse tables `reviews` and `findings`, mirrored from the store |
| `data/settings.json` | chosen projects (shared by dashboard and VS Code) |
| `data/auth.json` | 2-step lock: scrypt password hash, phone, on/off (mode 600) |
| `runs/*.json` | evaluation runs; `runs/distil.json` distil labs judge scores |
| `~/.hindsight/editor/` | opt-in editor signals |

Everything under `data/`, `runs/`, `models/` and `logs/` is git-ignored.

## Ask your history

`history_qa.py` is template-based question answering (no model writes SQL):

1. **Intent** from keywords: mistakes, strengths, projects, testing, trend, areas, weekday (else → coach).
2. **Time window**: today, yesterday, this/last week, this/last month, last N days, overall; default 30 days.
3. **Area** if named (prompt, design, debug, verification, security).
4. One of six fixed SQL statements runs in chDB with typed parameters `{start:Date}`, `{end:Date}`,
   `{projects:String}`; nothing from the question becomes SQL text. Trends run the query for the window and the one
   before it and compare.
5. Rows → a spoken-style sentence; the SQL is returned for display.

## Live nudges

`vscode-extension/live.js` tails the open folder's session logs every 2 s (only files that resolve inside
`~/.claude/projects` or `~/.codex/sessions`, opened read-only with `O_NOFOLLOW`), replays existing content silently to
build context, and runs the same rules incrementally per session. Heredoc bodies are ignored when checking commands.
