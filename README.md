# Hindsight: an offline reviewer for your AI coding sessions

Built at Big Berlin Hack 2026, for the **Going Offline** track by distil labs.

Hindsight reads the session logs that Claude Code and Codex already write on your laptop. Once a day, a small fine-tuned
model reviews how *you* worked with the agent: prompt craft, design, debugging, verification and security.
Your code and prompts never leave the machine.

## How it works

```
~/.claude/projects/*.jsonl ┐                                         ┌─> CLI report / dashboard / extension
~/.codex/sessions/**.jsonl ┴─> ingest ─> rule-based findings ─> packet ─> local SLM ─> contract check ─┘
                                (exit codes, tests, risky       (≤9k chars,    (Qwen3.5-2B,  (only allowed dims,
                                 commands, vague prompts)        redacted)      fine-tuned)    verbatim quotes)
```

* **Rule-based findings** are measured facts: test runs passed or failed, risky commands, pasted secrets,
  "fix it" loops. The model never overrides them.
* **The model** scores only the dimensions the day gives material for (`SCORE ONLY`) and must back every score
  with a quote copied **word for word** from the packet. Code drops any score that breaks this, so a small model
  can't invent evidence.
* **Training**: a large teacher on Nebius labels real and synthetic packets. distil labs expands that set with
  synthetic data and fine-tunes the student.

## Pipeline

```bash
uv venv && uv pip install -e ".[dev]"
cp .env.example .env                       # add NEBIUS_API_KEY

hindsight packets                          # your local sessions -> data/local/packets.jsonl (redacted, git-ignored)
hindsight synth --n 80                     # fictional developer-days -> data/synthetic/packets.jsonl
hindsight label data/local/packets.jsonl data/synthetic/packets.jsonl   # teacher gold labels -> data/labeled.jsonl
hindsight export                           # -> data/distil-upload/{train,test,heldout}.jsonl + config + job description

distil dataset create --data data/distil-upload
distil dataset generate-synthetic-data-train <dataset-id>
distil slm create-from-dataset --dry-run <new-dataset-id>      # check cost first
distil slm create-from-dataset <new-dataset-id>
distil slm metrics <slm-id>                                     # distil's own teacher vs base vs tuned comparison
distil slm download --destination models/hindsight <slm-id>
```

## Running offline on a Mac

See [scripts/merge_adapter.py](scripts/merge_adapter.py). It merges the LoRA adapter, converts it to MLX and serves an
OpenAI-compatible endpoint on `127.0.0.1:8080`.

```bash
hindsight review                           # latest project-day, fully offline
hindsight eval --name base-2b  --base-url http://127.0.0.1:8081/v1 --model base
hindsight eval --name hindsight-2b --base-url http://127.0.0.1:8080/v1 --model hindsight
hindsight compare runs/base-2b.json runs/hindsight-2b.json
```

`hindsight eval` measures everything offline and without an LLM judge: valid JSON, schema, quotes found word for
word, coverage of the teacher's scores, agreement within 1 point, MAE, and latency.

## Layout

| path | what |
|---|---|
| `hindsight/ingest/` | Claude Code and Codex log parsers, grouping into (project, day) |
| `hindsight/signals.py` | rule-based findings and which dimensions apply |
| `hindsight/packet.py` | the redacted evidence packet (model input) |
| `hindsight/schema.py` | system prompt, JSON schema, contract check |
| `hindsight/dataset.py` | synthetic packets, teacher labels, distil labs export |
| `hindsight/evaluate.py` | held-out metrics |
| `distil/` | `config.yaml` and `job_description.json` for distil labs |
