# Getting started

## Requirements

- macOS on Apple silicon (M1 or newer). 8 GB RAM is enough: the 4B uses ~3 GB while running, the 2B lite model ~1 GB.
- Python 3.12 and [uv](https://docs.astral.sh/uv/).
- Sessions from **Claude Code** (`~/.claude/projects`) and/or **Codex** (`~/.codex/sessions`) on this machine.
- About 3 GB of free disk for the base model and adapter.
- Optional: VS Code, a distil labs account (to train your own model), Gradium / Vonage keys (voice, 2-step login).

## 1. Install

```bash
git clone https://github.com/Fender2003/BigBerlinHack.git && cd BigBerlinHack
uv venv && uv pip install -e ".[dev,analytics,voice,local]"
cp .env.example .env
```

Extras: `analytics` installs chDB (embedded ClickHouse) for Insights; `local` installs MLX and the tools to convert
the fine-tuned adapter. Pinned versions are in `requirements.txt` and `requirements-local.txt`.

## 2. Get the models (once, online)

```bash
# the fine-tuned reviewers: download the LoRA adapters from distil labs, convert them for MLX,
# and fetch the pinned 4-bit base for each
distil auth                                                                       # sign in to distil labs (browser)
scripts/install_tuned.sh 349c992f-4302-416d-9401-bc18f86ad8cc hindsight-4b 4b     # best, ~3 GB RAM
scripts/install_tuned.sh 7167b0c2-8ec4-4f2a-9111-e0187700fd8e hindsight-2b 2b     # lite, ~1 GB RAM
scripts/install_tuned.sh 0a6c96cc-6f56-42df-922c-17e53e9a7a3c sql-0.8b sql      # Ask your history SQL model, ~1 GB
```

The adapter is applied on top of the 4-bit base at load time, so no full-size merge is needed (see
[model.md](model.md#local-inference)).

## 3. Start the model and review a day

```bash
.venv/bin/hindsight model 4b                                     # 127.0.0.1:8080, keeps running (or: model 2b)
.venv/bin/hindsight days                                         # list your recent project-days
.venv/bin/hindsight review                                       # review the latest one
.venv/bin/hindsight review --project myapp --day 2026-11-27      # a specific day
.venv/bin/hindsight review --last 10                             # the 10 most recent days
```

Reviews are saved to `data/reviews.jsonl` and appear in the dashboard and VS Code.

## 4. Open the dashboard

```bash
.venv/bin/hindsight serve      # http://127.0.0.1:8765 (also starts the SQL model on :8082)
```

Use **☰ Choose projects** to pick which projects you see. Tabs: *Projects*, *Trends* (with the weekly report),
*Insights* (ClickHouse), *Base vs fine-tuned*. The **🎙 Ask your history** button answers questions about your days.

## 5. Install the VS Code extension

```bash
code --install-extension vscode-extension/hindsight-review-0.8.1.vsix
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
