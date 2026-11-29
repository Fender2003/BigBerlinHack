# Integrations: APIs, frameworks and tools

| | Kind | When | Online? |
|---|---|---|---|
| [distil labs](#distil-labs) | training platform | build time | yes |
| [Nebius Token Factory](#nebius-token-factory) | LLM API (teacher) | build time | yes |
| [MLX / mlx-lm](#mlx) + [Qwen3.5-4B / 2B](#qwen35-4b--2b) | local inference | every review | **no** |
| [ClickHouse (chDB)](#clickhouse-chdb) | embedded analytics database | dashboard, CLI, Ask | **no** |
| [Gradium](#gradium) | voice API | Ask your history (optional) | yes |
| [Vonage Verify](#vonage-verify) | 2FA API | dashboard login (optional) | yes |
| [Aikido](#aikido) | security scanner | development | yes |
| [VS Code API](#vs-code-extension-api) | editor extension | while you work | **no** |
| [Python stdlib, httpx](#python) | server, HTTP client | everywhere | – |

## distil labs

Fine-tunes the small reviewer. We upload a dataset folder (`config.yaml`, `job_description.json`, `train.jsonl`,
`test.jsonl`, rows `{"messages": [user packet, assistant JSON]}`), let GLM-5.3 generate ~1,500 more validated examples,
and fine-tune Qwen3.5-4B and Qwen3.5-2B (LoRA).

- CLI: `distil dataset create`, `distil dataset generate-synthetic-data-train`, `distil teacher-evaluation
  create-from-dataset`, `distil slm create-from-dataset`, `distil slm status|logs|metrics|download|download-predictions`.
- Config: [distil/config.yaml](../distil/config.yaml) (teacher/judge `zai.glm-5.3-low-thinking`,
  `llm_num_parallel_requests: 32`, validator, mutators, 2 epochs, 4 × 4 batch, lr 2e-4).
- Output: a PEFT LoRA adapter → `scripts/peft_to_mlx.py` → MLX. Runs: [distil/RUNS.md](../distil/RUNS.md).

## Nebius Token Factory

OpenAI-compatible API (`https://api.tokenfactory.nebius.com/v1/chat/completions`) used at build time:
**DeepSeek-V4-Pro** writes the answer key for every training and test day (`hindsight label`), and
**DeepSeek-V4.1-Flash** writes the fictional developer-days (`hindsight synth`). Only redacted packets are sent.
Client: `hindsight/llm.py` (`teacher()`, retries on 429/5xx, JSON-schema response format with fallback).

## MLX

Apple's array framework; `mlx-lm` serves the model with an OpenAI-compatible API (`mlx_lm.server`). We load
the 4-bit `mlx-community/Qwen3.5-4B` / `Qwen3.5-2B` bases (pinned revisions) and apply the converted LoRA adapter with `--adapter-path`;
thinking is disabled via `--chat-template-args '{"enable_thinking": false}'`, temperature 0.
Scripts: `scripts/serve_local.sh`, `scripts/peft_to_mlx.py`.

## Qwen3.5-4B / 2B

The student models (Apache 2.0): the 4B is the default reviewer, the 2B the lite option (`hindsight model 2b|4b`).
Qwen3.5 small models are vision-language checkpoints (`Qwen3_5ForConditionalGeneration`); our tooling handles that.
Configs: `distil/config.4b.yaml`, `distil/config.yaml`.

## ClickHouse (chDB)

[chDB](https://clickhouse.com/chdb) is ClickHouse embedded in the Python process: on-disk tables in
`data/hindsight.chdb`, no server, works offline.

- Tables `reviews` and `findings`, mirrored from the review store (`analytics.sync`, `INSERT ... FROM
  format(JSONEachRow, {data:String})`).
- Insights queries (`analytics.QUERIES`), Ask-your-history queries (`history_qa.SQL`), `hindsight sql` (read-only:
  single SELECT / WITH / SHOW / DESCRIBE / EXPLAIN).
- All values are typed query parameters (`{start:Date}`, `{projects:String}`, ...); no SQL is built from user text.

## Gradium

Realtime voice API, used by **Ask your history**:

- **Speech-to-text:** `POST https://api.gradium.ai/api/speech/asr?input_format=wav&json_config={"language":"en"}`,
  body = WAV from the browser microphone, response NDJSON `text` events (`voice.transcribe`).
- **Text-to-speech:** `POST https://api.gradium.ai/api/speech/tts` with `{"text", "voice_id", "output_format": "wav",
  "only_audio": true}` (`voice.speak`), played in the browser or with `afplay` from VS Code.
- Auth header `x-api-key` from `GRADIUM_API_KEY`; the key never reaches the browser (calls go through the local
  server: `/api/listen`, `/api/speak`). Text is capped at 700 characters, audio at 2 MB.

## Vonage Verify

2-step login for the dashboard (`hindsight/auth.py`, `web/login.html`):

1. **Trigger:** any dashboard request without a session → `/login`.
2. **Password:** checked against a salted scrypt hash (`data/auth.json`, mode 600); 5 failures per 10 minutes max.
3. **Delivery:** `POST https://api.nexmo.com/v2/verify` with `{"brand": "Hindsight", "code_length": 6,
   "workflow": [{"channel": "sms", "to": "<E.164 digits>"}]}` (Basic auth with API key + secret) → `request_id`.
4. **Verification:** `POST https://api.nexmo.com/v2/verify/{request_id}` with `{"code"}` → `status: completed`;
   3 tries, 5-minute window.
5. **Result:** a random 256-bit session (only its SHA-256 is stored), cookie `HttpOnly; SameSite=Strict`, 12 hours;
   otherwise access denied. Fails closed when Vonage is unreachable; `hindsight lock off` is the local recovery.

## Aikido

Aikido scanned the GitHub repository (SAST, dependencies, secrets, malware, licences). We fixed what it found:

| Finding | Fix |
|---|---|
| file inclusion via `open(path)` (Python, medium) | all file access through `hindsight/safe_io.py`: realpath inside allowed folders, expected file types |
| file inclusion in `live.js` (high) | log files only inside `~/.claude/projects` / `~/.codex/sessions`, opened read-only with `O_NOFOLLOW` |
| SSRF in `extension.js` (low) | `localUrl()`: http, loopback hosts only, no credentials in URLs |
| generic API key in git history (low) | a fake test fixture, removed from code; tests now build fake keys at runtime |

Also checked locally with semgrep (python, javascript, secrets, security-audit), bandit and pip-audit: 0 findings.
See [SECURITY.md](../SECURITY.md).

## Model Context Protocol (MCP)

`hindsight mcp` is an MCP server (stdio, JSON-RPC 2.0, standard library only) so coding agents can call Hindsight's
tools; Agent Skills (`skills/*/SKILL.md`) tell Claude Code / Codex when to use them. No network. See
[mcp-and-skills.md](mcp-and-skills.md).

## VS Code extension API

`vscode-extension/` (plain JavaScript, no build step): a webview view (`hindsight.today`), view-title commands,
status bar item, workspace/global configuration, webview panel for the weekly report, `child_process.execFile` to the
`hindsight` CLI (no shell), and a 2-second poll of the agent logs for live nudges. Webviews use a CSP with per-render
nonces and no remote resources.

## Python

Standard library `http.server` for the dashboard (no web framework, no CDN), `httpx` for outbound calls, `hashlib.scrypt`
for passwords, `pytest` for tests. Runtime dependencies are pinned in `requirements.txt` / `requirements-local.txt`.
