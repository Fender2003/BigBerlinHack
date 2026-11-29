# distil labs runs

| when (UTC+1) | what | id | notes |
|---|---|---|---|
| 2026-11-28 12:40 | seed dataset upload | `2144840c-0f3a-4f23-996d-0c3d8121c765` | 98 train / 53 test (79 real + 75 synthetic packets, teacher DeepSeek-V4-Pro) |
| 2026-11-28 12:45 | synthetic train data (3000 target, GLM-5.3-flash) | `9bd1dcd2-1377-4da4-9317-327e10916b92` | est. $13.39 |
| 2026-11-28 13:13 | synthetic train data (2500 target, GLM-5.3 full) | `21bc67c3-79d2-467b-84a1-2540f8c725e6` | cancelled: ~3 rows/min, would take ~12 h |
| 2026-11-28 13:31 | synthetic train data (1000 target, GLM-5.3 full) | `83a66ce4-429d-4d20-b914-0e550e0d86a7` | est. $34.33, config `distil/config.glm53.yaml` |
| 2026-11-28 13:50 | training #1: Qwen3.5-2B on flash synthgen | `d53bf9b3-dfcb-4d21-a40e-87299fe4dbfc` | est. $4.44, 17.7M SFT tokens |
| 2026-11-28 14:05 | cancelled GLM-5.3 1000-row batch (old rubric) | `83a66ce4-429d-4d20-b914-0e550e0d86a7` | rubric v2 replaces it |
| 2026-11-28 14:40 | **rubric v2** seed dataset | `905d68f4-67c3-40bd-8849-c725f1abe2c6` | 103 train / 56 test (80 real + 80 synthetic, teacher DeepSeek-V4-Pro); teacher self-check useful 1.0 |
| 2026-11-28 14:41 | v2 synthgen, 3000 rows, GLM-5.3-flash | `d4aab3c9-9cc7-4895-ac5e-e5fcd0d4be99` | → training #2 |
| 2026-11-28 14:41 | v2 synthgen, 1000 rows, GLM-5.3 | `dce8ba50-7ea1-4634-b1a4-8af07940b4b6` | → training #3 |
| 2026-11-28 14:39 | training #1 (rubric v1, flash data) finished | `d53bf9b3-dfcb-4d21-a40e-87299fe4dbfc` | distil judge: base 1.9% → tuned 64.2% (reference-free 3.8% → 73.6%); adapter downloaded |
| 2026-11-28 14:43 | cancelled both v2 batches (inside the 30-min refund window) | `d4aab3c9…`, `dce8ba50…` | switching to the distil-labs/hackathon playbook settings |
| 2026-11-28 14:43 | **hackathon config** synthgen, 1500 rows, GLM-5.3, 32 parallel, validator + 3 mutators | `7becbb7e-d566-4ad3-bfb7-45d051200fac` | est. $50.89 → trains 2B and 4B at once (2 epochs, 4x4, lr 2e-4) |
| 2026-11-28 14:43 | teacher evaluation x2 (noise check) on rubric-v2 seed | `60f88693-7993-4bd5-abd9-d715e4b7fd7d`, `cf2e8096-23e1-4736-babf-86b011556536` | est. $1.01 each |
| 2026-11-28 18:31 | hackathon synthgen finished: 1509 rows | `7becbb7e-d566-4ad3-bfb7-45d051200fac` | |
| 2026-11-28 18:31 | **training #2: Qwen3.5-2B** (2 epochs, 4x4, lr 2e-4) | `7f6476ba-5bd9-42e5-ae3b-3454c79903d2` | |
| 2026-11-28 18:31 | **training #3: Qwen3.5-4B** (same data/settings) | `22b4a29a-9fb5-4c0c-af35-2523a1dee259` | |
| 2026-11-28 19:01 | cancelled #2/#3: stuck on distil's launcher ("Lost the SkyPilot API server") for 30 min; distil team said retry | `7f6476ba…`, `22b4a29a…` | |
| 2026-11-28 19:02 | **training #2 retry: Qwen3.5-2B** | `8895678e-0cb9-41c6-85c9-88db45b66958` | |
| 2026-11-28 19:02 | **training #3 retry: Qwen3.5-4B** | `5a743bf6-5b0d-44ba-996f-54d9dfc14ce9` | |
| 2026-11-28 20:39 | retry #2 after distil fixed their launcher | 2B `bd604edb-48bf-4ae4-a641-e0774c8496a8`, 4B `525c0cb8-1369-4bbe-b100-9accb3e0d2df` | |
| 2026-11-28 21:31 | retry #3 after distil fixed their launcher config | 2B `7167b0c2-8ec4-4f2a-9111-e0187700fd8e`, 4B `89c0ae4e-6da7-43aa-8d0a-c70403354dbe` | |
| 2026-11-28 22:15 | extra 2B (backup, same data/config; the two above stay queued) | `d4d48700-acb2-4cef-b0e2-28e97e0fab7a` | |
| 2026-11-28 23:23 | 4B failed: CUDA OOM (batch 4x4, long rows); retried with 2x8 + memory_optimized_training | `349c992f-4302-416d-9401-bc18f86ad8cc` | |
| 2026-11-28 23:31 | **training #2 (2B backup) SUCCESS: shipped** | `d4d48700-acb2-4cef-b0e2-28e97e0fab7a` | distil judge 0% -> 30%; offline useful 77%, principle-named reasons 52/56 |
| 2026-11-28 23:53 | **training #3 (4B, memory-safe retry) SUCCESS** | `349c992f-4302-416d-9401-bc18f86ad8cc` | distil judge 3.6% -> 71.4% (teacher 50-54%) |
| 2026-11-28 23:58 | 2B (first of the two 2B runs) SUCCESS | `7167b0c2-8ec4-4f2a-9111-e0187700fd8e` | see distil judge in runs/distil.json |
| 2026-11-29 01:46 | **final offline evals** (56 held-out days, our check) | 4B `349c992f…`, 2B `7167b0c2…` | 4B 87% useful (teacher 89%), 2B 75%; 2B `7167b0c2` kept (distil judge 50% vs 30.4% for `d4d48700`) |
| 2026-11-29 03:55 | **SQL model (Ask your history), Qwen3.5-0.8B** | `0a6c96cc-6f56-42df-922c-17e53e9a7a3c` | distil judge 3.3% -> 80.0%; execution match on our history 3.3% -> 83.3% |
