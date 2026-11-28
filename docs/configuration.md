# Configuration

## `.env` (repository root, git-ignored; template in `.env.example`)

| Variable | Default | Used by |
|---|---|---|
| `HINDSIGHT_LOCAL_BASE_URL` | `http://127.0.0.1:8080/v1` | the local reviewer model (any OpenAI-compatible server) |
| `HINDSIGHT_LOCAL_MODEL` | `default_model` | model name sent to it (mlx_lm.server uses `default_model`) |
| `HINDSIGHT_LOCAL_MAX_TOKENS` | `1500` | max output tokens for reviews |
| `HINDSIGHT_TIMEZONE` | `Europe/Berlin` | how sessions are split into days |
| `NEBIUS_API_KEY` | – | teacher labels and synthetic days (build time only) |
| `HINDSIGHT_TEACHER_MODEL` | `deepseek-ai/DeepSeek-V4-Pro-0813` | answer-key teacher |
| `HINDSIGHT_SYNTH_MODEL` | `deepseek-ai/DeepSeek-V4.1-Flash-1017-fast` | fictional day generator |
| `HINDSIGHT_TEACHER_BASE_URL` | Nebius Token Factory | any OpenAI-compatible endpoint |
| `GRADIUM_API_KEY`, `HINDSIGHT_VOICE_ID` | –, Marlowe (en-US) | voice (optional) |
| `VONAGE_API_KEY`, `VONAGE_API_SECRET` | – | 2-step lock (optional) |
| `HINDSIGHT_ALLOWED_DIRS` | – | extra folders Hindsight may read/write (path-separated) |
| `HINDSIGHT_EDITOR_DIR` | `~/.hindsight/editor` | editor signals location |

## VS Code settings (`hindsight.*`)

| Setting | Default | |
|---|---|---|
| `liveNudges` | `true` | live coach while you work |
| `autoReview` / `autoReviewTime` | `true` / `18:30` | automatic end-of-day review |
| `trackEditor` | `false` | opt-in editor signals |
| `serverUrl` | `http://127.0.0.1:8765` | dashboard server (loopback only) |
| `modelUrl` | `http://127.0.0.1:8080/v1` | local model (loopback only) |
| `cliPath` | `hindsight` (auto-detects `.venv/bin/hindsight`) | CLI used when the server is not reachable |

## distil labs

`distil/config.yaml` (2B) and `distil/config.4b.yaml` (4B): task, student, teacher, synthetic generation (target,
validator, mutators), tuning, judge. `distil/job_description.json` is generated from the code contract
(`hindsight job-description`).

## Files and folders

See [architecture.md](architecture.md#storage). Models live in `models/` (`base-mlx`, `*-adapter`, `*-download`).
