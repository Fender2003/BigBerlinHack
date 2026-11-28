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
     └► distil labs: GLM-5.3 writes ~1,500 more examples (validator + mutators) ─► fine-tune Qwen3.5-2B (LoRA)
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
scripts/install_tuned.sh <slm-id> hindsight 2b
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
at load time: ~1 GB RAM for 2B. Verified exact against a hand-computed LoRA layer (relative error 0.0).

```bash
ADAPTER=models/hindsight-adapter scripts/serve_local.sh tuned   # 127.0.0.1:8080, thinking disabled, temperature 0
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

| | Base Qwen3.5-2B | Fine-tuned #1 (first rubric) | **Fine-tuned #2** (principle rubric, shipped) | GLM-5.3 (cloud teacher) |
|---|---|---|---|---|
| matches schema | 59% | 91% | **95%** | 52-55% |
| quotes copied verbatim | 83% | 92% | **92%** | 91-93% |
| within 1 point of the answer key | 85% | 97% | **94%** | 97-99% |
| **useful score rate** | **57%** | 81% | **77%** | 89-91% |
| reasons name the principle | – | 1 / 56 days | **52 / 56 days** | – |
| seconds per day, M1 8 GB, offline | 22 | 15 | **17** | cloud |
| distil labs judge (principle rubric) | 0% | – | **30%** (ref-free 52%) | 50-54% |

Training #2 (`d4d48700…`) is the shipped model: same grounding as #1, and it follows the principle rubric that the
panel and dashboard display. distil labs' judge on the first rubric's test set for #1: base 1.9% -> 64.2%.
