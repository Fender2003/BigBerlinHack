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
