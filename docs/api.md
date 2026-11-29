# HTTP API (local dashboard server)

`hindsight serve` exposes a small JSON API on **127.0.0.1:8765**. It is for the dashboard and the VS Code extension;
it is not meant to be exposed beyond the machine.

**Guards on every request:** the `Host` header must be `127.0.0.1`, `localhost` or `[::1]` (DNS-rebinding guard, else
403); responses carry a strict Content-Security-Policy, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`,
`Referrer-Policy: no-referrer`. POST requests must be same-origin and ≤ 2 MB. When the 2-step lock is on, every
endpoint except the login ones needs the `hs_session` cookie (401 for `/api/*`, 302 to `/login` for pages).

## GET

| Endpoint | Returns |
|---|---|
| `/` | the dashboard (per-request CSP nonce) |
| `/login` | the 2-step login page |
| `/api/reviews[?project=P]` | all reviews (latest per project-day) |
| `/api/summary` | per-project averages per area |
| `/api/today[?project=P]` | one project's latest review, its 14-day history, the chosen projects |
| `/api/sqleval` | SQL model evals (`runs/sql/`), distil judge, whether the model is running |
| `/api/model` | which local reviewer is running (read-only; switch in VS Code or with `hindsight model`) |
| `/api/settings` | chosen projects (`explicit`: set by the user) |
| `/api/runs` | evaluation runs from `runs/*.json` (raw model outputs stripped) |
| `/api/distil` | distil labs judge scores (`runs/distil.json`) |
| `/api/insights?projects=a,b` | ClickHouse Insights rows + the SQL of each card |
| `/api/digest?projects=a,b` | weekly report JSON + `markdown` + `script` |
| `/api/rules?project=P` | suggested agent rules, project folder, test command |
| `/api/script?key=K` | a spoken version of one review |
| `/api/voice` | `{"gradium": bool}` |
| `/api/lock` | `{"enabled": bool, "unlocked": bool}` |

## POST (JSON body, same-origin)

| Endpoint | Body | Returns |
|---|---|---|
| `/api/ask` | `{"question": "...", "projects": [...]}` | `{"answer", "sql"?, "engine"?}` |
| `/api/listen` | WAV audio (`Content-Type: audio/wav`) | `{"text"}` via Gradium STT |
| `/api/speak` | `{"text"}` or `{"key"}` | WAV audio via Gradium TTS (503 without a key) |
| `/api/listen/start` | – | opens a Gradium streaming transcription; returns `{sid}` |
| `/api/listen/chunk?sid=` | raw 24 kHz 16-bit mono PCM (`application/octet-stream`, ≤ 192 KB) | words recognised so far `{text}` |
| `/api/listen/stop?sid=` | – | ends the stream, returns the final `{text}` (sessions expire after 60 s) |
| `/api/settings` | `{"projects": [...]}` | saved settings |
| `/api/rules/apply` | `{"project", "file": "CLAUDE.md"\|"AGENTS.md", "rules": [suggested texts]}` | `{"written": path}` |
| `/api/login/password` | `{"password"}` | sends the SMS code; sets `hs_pending` |
| `/api/login/code` | `{"code"}` | on success sets `hs_session` (12 h) |
| `/api/logout` | `{}` | clears the session |

## Review object

```json
{"key": "shop@2026-11-28", "project": "shop", "day": "2026-11-28", "model": "...", "origin": "local-model|teacher",
 "judgment": {"summary": "...", "dimensions": {"prompt_craft": {"score": 4, "reason": "...", "quote": "..."}, "...": {}},
              "moments": [{"kind": "strength|risk", "note": "...", "quote": "..."}]},
 "stats": {"scored": 4, "kept": 4, "dropped_not_allowed": 0, "dropped_bad_quote": 0},
 "findings": ["[-] verification: last test run of the day failed", "..."],
 "day_stats": {"chats": 2, "turns": 14, "lines_changed": 380, "test_runs": 3, "failed_commands": 2}}
```

## ClickHouse tables (`hindsight sql`)

`reviews(key, project, day Date, origin, model, day_score, prompt_craft, design, debugging, verification, security,
turns, lines_changed, test_runs, failed_commands, summary)` ·
`findings(key, project, day Date, positive UInt8, dimension, message, kind)`
