# Model & evaluation

## The task

Input: one evidence packet (a developer-day, ≤ 9,000 characters). Output: one JSON review (scores for allowed areas,
principle-named reasons, verbatim quotes, summary, moments). The system prompt is `hindsight/schema.py:SYSTEM_PROMPT`;
it is also distil labs' `task_description` (`distil/job_description.json`), so training, evaluation and local use
share exactly one contract.

## Training pipeline

```
your sessions ──► packets (80 real days) ─┐
fictional days (80, DeepSeek-V4.1-Flash) ─┴► teacher labels (DeepSeek-V4-Pro on Nebius) ─► 103 train / 56 test
     └► distil labs: GLM-5.3 writes ~1,500 more examples (validator + mutators) ─► fine-tune Qwen3.5-4B and -2B (LoRA)
            └► download adapter ─► convert to MLX ─► serve on the Mac
```

```bash
hindsight packets                       # your sessions -> data/local/packets.jsonl (redacted)
hindsight synth --n 80                  # fictional developer-days (covers habits your history lacks)
hindsight label data/local/packets.jsonl data/synthetic/packets.jsonl   # answer key -> data/labeled.jsonl
hindsight export                        # data/distil-upload/{train,test,heldout}.jsonl + config + job description

distil dataset create --data data/distil-upload
distil dataset generate-synthetic-data-train --config distil/config.yaml <dataset-id>
distil slm create-from-dataset --config distil/config.yaml <new-dataset-id>      # 2B
distil slm create-from-dataset --config distil/config.4b.yaml <new-dataset-id>   # 4B
scripts/install_tuned.sh <4b-slm-id> hindsight-4b 4b
scripts/install_tuned.sh <2b-slm-id> hindsight-2b 2b
```

**Labels.** The teacher's answers pass the same contract check; 95% of its scores were kept (non-verbatim quotes are
dropped). Teacher self-consistency on held-out days: 97-100% useful.

**distil labs settings** (`distil/config.yaml`), following the hackathon playbook for long JSON outputs:
GLM-5.3 (low thinking) as teacher and judge, `llm_num_parallel_requests: 32`, 1,500 generated rows, a validator that
re-derives the review and rejects rows with non-verbatim quotes, scores outside SCORE ONLY, contradictions with
findings or reasons without a principle, three mutators (developer quality, practice shown, day size), 2 epochs,
batch 4 × 4, learning rate 2e-4, LoRA r 64. Run log: [distil/RUNS.md](../distil/RUNS.md).

## Local inference

distil labs delivers a PEFT LoRA adapter (vLLM-oriented). On an 8 GB Mac we do not merge it into full bf16 weights
(that needs 5 GB RAM for 2B, 9 GB for 4B). `scripts/peft_to_mlx.py` converts the adapter to MLX's format
(`lora_a = Aᵀ`, `lora_b = Bᵀ`, `scale = α / r`) and `mlx_lm.server --adapter-path` applies it on top of the 4-bit base
at load time: ~1 GB RAM for 2B, ~3 GB for 4B (`--kv-bits 8 --prompt-cache-size 1` keep long days in memory). Verified exact against a hand-computed LoRA layer (relative error 0.0).

```bash
hindsight model 4b                       # or 2b: (re)starts 127.0.0.1:8080, thinking off, temperature 0
scripts/serve_local.sh base                                      # untrained base on :8081 for comparisons
```

`scripts/merge_adapter.py` remains for machines with more RAM (handles Qwen3.5's vision-language architecture,
pinned Hugging Face revisions).

## Evaluation

All offline and deterministic (`hindsight/evaluate.py`), on the 56 held-out days:

| Metric | Meaning |
|---|---|
| json_ok / schema_ok | parseable JSON / matches the schema |
| quote_ok | share of emitted quotes found verbatim in the packet |
| kept_rate | share of emitted scores that survive the contract |
| coverage | share of the answer key's scores the model also scored (after the contract) |
| within1 / exact / mae | agreement with the answer key on areas both scored |
| false_scores | scores where the answer key had none |
| **useful_score_rate** | answer-key scores reproduced, grounded and within 1 point (the headline) |
| median_seconds | latency per day on the Mac |

```bash
hindsight eval --name base-2b --base-url http://127.0.0.1:8081/v1
hindsight eval --name hindsight-2b --base-url http://127.0.0.1:8080/v1
hindsight score-file <distil-predictions.jsonl> --name teacher-glm   # score distil's teacher/SLM predictions the same way
hindsight compare runs/base-2b.json runs/hindsight-2b.json
hindsight distil-metrics --slm <id> --teacher <id>                  # distil labs' own judge, for the dashboard
```

## Results

**distil labs judge** (their platform's LLM-as-a-judge, GLM-5.3; a day passes only if the whole review is right):

| | Base | Fine-tuned |
|---|---|---|
| **Qwen3.5-4B** (best, default) | 3.6% | **71.4%**, above its own GLM-5.3 teacher (51.8%) |
| **Qwen3.5-2B** (lite) | 0% | **50.0%**, on par with the teacher |

**Our offline check** (code, no AI judge; a score is *useful* when the answer key scored that area, the quote is
verbatim in the day, and the score is within 1 point):

| | Base 2B | Fine-tuned 2B | **Fine-tuned 4B** | GLM-5.3 (cloud teacher) |
|---|---|---|---|---|
| **useful score rate** | 57% | 75% | **87%** | 89% |
| quotes copied verbatim | 83% | 91% | 90% | 91% |
| within 1 point of the answer key | 85% | 94% | **99%** | 97% |
| valid review (matches schema) | 59% | 93% | **98%** | 52% |
| seconds per day, M1 8 GB, offline | 22 | 18 | 40 | cloud |

Both students are installed; switch in the VS Code panel (2B / 4B toggle) or with `hindsight model 2b|4b`.
The 4B (~3 GB RAM) is the default; the 2B (~1 GB, twice as fast) is the lite option.

Shipped: 4B `349c992f…` and 2B `7167b0c2…`. A second 2B run with the same config (`d4d48700…`) scored 77% on our
check but only 30.4% on distil's judge, so we kept `7167b0c2`. Earlier first-rubric model: distil judge 1.9% -> 64.2%
on that rubric's test set. All runs: [distil/RUNS.md](../distil/RUNS.md).

### Ask your history: the SQL model

A second, separate student: **Qwen3.5-0.8B** fine-tuned by distil labs to turn a question into one ClickHouse query
over your history (`hindsight/nl2sql.py`). 45 hand-written seed pairs and 30 held-out test pairs, every target query
executed against the real history before upload (`scripts/sql_seeds.py`); GLM-5.3 generated ~1,000 more
(validator + topic / time / phrasing mutators). Config: `distil/sql/`. SLM `0a6c96cc…`.

| 30 held-out questions | Base 0.8B | **Fine-tuned 0.8B** |
|---|---|---|
| answered correctly (query run on your history returns the reference rows) | 3.3% | **83.3%** |
| query runs at all | 43% | **100%** |
| distil labs judge (GLM-5.3) | 3.3% | **80.0%** (reference-free 93.3%) |
| seconds per question, M1 8 GB | 2.2 | **1.1** |

It runs on `127.0.0.1:8082` (~1 GB, started by `hindsight serve`). Model-written SQL only runs if it is a single SELECT
over `reviews` / `findings` (no writes, other tables, file/url functions or SETTINGS), in a read-only session capped
at 200 rows and 5 s; otherwise Ask falls back to fixed queries.

### Public test days

The 28 synthetic held-out days (fictional, generated by DeepSeek-V4.1-Flash) and their answer key are in
`data/samples/heldout-synthetic.jsonl`; our scores on them are in `heldout-synthetic.results.json` (useful score rate:
base 2B 69%, fine-tuned 2B 82%, fine-tuned 4B 86%, GLM-5.3 89%). The released adapters
([models-v1](https://github.com/Fender2003/BigBerlinHack/releases/tag/models-v1), `scripts/install_tuned.sh --release`)
reproduce them with `hindsight eval --heldout data/samples/heldout-synthetic.jsonl`.

### Two graders, two views

Our check gives partial credit score by score, and code already does part of the job (the rules decide which areas may
be scored, the contract drops invalid quotes), so even the untrained base reaches 57%. distil's judge fails a day on
any single problem (broken JSON, a reason without a principle), so it separates the models far more sharply
(0% -> 50%, 3.6% -> 71%). We report distil's judge as the headline and our check as the evidence that grounding holds.
