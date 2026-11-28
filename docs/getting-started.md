# Getting started

## Requirements

- macOS on Apple silicon (M1 or newer). 8 GB RAM is enough for the 2B model (~1-2 GB while running).
- Python 3.12 and [uv](https://docs.astral.sh/uv/).
- Sessions from **Claude Code** (`~/.claude/projects`) and/or **Codex** (`~/.codex/sessions`) on this machine.
- About 3 GB of free disk for the base model and adapter.
- Optional: VS Code, a distil labs account (to train your own model), Gradium / Vonage keys (voice, 2-step login).

## 1. Install

```bash
git clone https://github.com/Fender2003/BigBerlinHack.git && cd BigBerlinHack
uv venv && uv pip install -e ".[dev,analytics,local]"
cp .env.example .env
```

Extras: `analytics` installs chDB (embedded ClickHouse) for Insights; `local` installs MLX and the tools to convert
the fine-tuned adapter. Pinned versions are in `requirements.txt` and `requirements-local.txt`.

## 2. Get the models (once, online)

```bash
# the base model, 4-bit MLX (~1.6 GB)
.venv/bin/python -c "from huggingface_hub import snapshot_download as s; s('mlx-community/Qwen3.5-2B-4bit', local_dir='models/base-mlx')"

# the fine-tuned reviewer: download the LoRA adapter from distil labs and convert it for MLX
distil auth                                     # sign in to distil labs (browser)
scripts/install_tuned.sh <slm-id> hindsight 2b  # -> models/hindsight-adapter
```

The adapter is applied on top of the 4-bit base at load time, so no full-size merge is needed (see
[model.md](model.md#local-inference)).

## 3. Start the model and review a day

```bash
ADAPTER=models/hindsight-adapter scripts/serve_local.sh tuned   # 127.0.0.1:8080, leave it running
.venv/bin/hindsight days                                         # list your recent project-days
.venv/bin/hindsight review                                       # review the latest one
.venv/bin/hindsight review --project myapp --day 2026-11-27      # a specific day
.venv/bin/hindsight review --last 10                             # the 10 most recent days
```

Reviews are saved to `data/reviews.jsonl` and appear in the dashboard and VS Code.

## 4. Open the dashboard

```bash
.venv/bin/hindsight serve      # http://127.0.0.1:8765
```

Use **☰ Choose projects** to pick which projects you see. Tabs: *Projects*, *Trends* (with the weekly report),
*Insights* (ClickHouse), *Base vs fine-tuned*. The **🎙 Ask your history** button answers questions about your days.

## 5. Install the VS Code extension

```bash
code --install-extension vscode-extension/hindsight-review-0.7.3.vsix
```

Reload VS Code and click the **eye icon** in the activity bar. The toolbar of the *Today* view has: ✨ review today,
📅 your week, ☑ agent rules, 📊 dashboard, ⟳ refresh. Switches for live nudges, the automatic review and editor
signals are under **Settings** at the bottom of the panel. See [features.md](features.md#vs-code-extension).

## 6. Go offline

Turn off Wi-Fi. Reviews (`hindsight review`, ✨ in VS Code), the dashboard, Insights, agent rules, the weekly report,
live nudges and typed questions all keep working. Only the optional online features pause: spoken questions (Gradium)
and the SMS login (Vonage).

## Optional: voice and 2-step login

```bash
# .env
GRADIUM_API_KEY=...          # studio.gradium.ai, free tier is enough
VONAGE_API_KEY=...           # dashboard.nexmo.com
VONAGE_API_SECRET=...
```

```bash
.venv/bin/hindsight lock setup   # dashboard password + phone number; turns the lock on
```

## Optional: train your own reviewer

See [model.md](model.md#training-pipeline): build packets from your sessions, label them with a teacher, export to
distil labs, generate synthetic data, train, install.
