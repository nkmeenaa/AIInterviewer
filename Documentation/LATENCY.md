# Latency and Memory Report

Measured my system (`main.py:AIInterviewer`) on all six sample candidates using the shared ranking job description (`ranking/job_description.md`) and `examples/scripts/demo_script.json`, plus one real non-placeholder `ai_only` run to time `record()` and `report()` with the LLM active.

## Hardware

- **Primary measurement machine:** Kaggle Notebook, NVIDIA Tesla T4 (16 GB VRAM, `T4 x2` session, Driver 580.178.04), Python 3.13.16, `llama-cpp-python==0.3.37` (`cu124` wheel)
- **Model:** `mistral-7b-instruct-v0.2.Q4_K_M.gguf` (4.1 GiB on disk, SHA256 `3e0039fd0273fcbebb49228943b17831aadd55cbcbf56f0af00499be2040ccf9`)
- **Limits:** `start` 600s, `rank` 600s, every other method 20s

## Results on NVIDIA Tesla T4 (all 6 candidates, demo script)

| Candidate | `start` | `suggest` mean / max | `report` | Peak RAM (`ru_maxrss`) | Exit / Violations |
| --- | ---: | ---: | ---: | ---: | --- |
| `candidate_01` | 13.68s | 1.02s / 1.63s | 0.00s | 4,680,084 KB (4.46 GiB) | 0 / 0 |
| `candidate_02` | 13.43s | 1.09s / 1.74s | 0.00s | 4,680,284 KB (4.46 GiB) | 0 / 0 |
| `candidate_03` | 11.85s | 1.10s / 1.76s | 0.00s | 4,680,468 KB (4.46 GiB) | 0 / 0 |
| `candidate_04` | 12.80s | 1.00s / 1.60s | 1.40s | 4,680,136 KB (4.46 GiB) | 0 / 0 |
| `candidate_05` | 12.90s | 1.19s / 1.84s | 0.00s | 4,680,436 KB (4.46 GiB) | 0 / 0 |
| `candidate_06` | 14.10s | 1.08s / 1.68s | 0.00s | 4,679,716 KB (4.46 GiB) | 0 / 0 |

`record()` and `report()` are near zero on `demo_script.json` for clean candidates because the script uses placeholder answers. `candidate_04` still called the LLM in `report()` (1.40s) because of the three prompt injections it found in `jotter-api`.

## Real LLM Timing (`ai_only`, non-placeholder answers)

On Kaggle T4 (`t4-evasive`, `candidate_01`, 4 typoed evasive answers: `"dont know"`, `"currenly didt remember"`, `"i cpoied it from ai"`, `"i dont know"`):

- `start`: 13.03s (limit 600s)
- `suggest`: mean 1.29s, max 1.89s (limit 20s)
- `record`: mean 2.18s, max 2.66s (limit 20s)
- `report`: 1.56s (limit 20s)
- Peak RAM: 4,680,320 KB (4.46 GiB)
- Verdict: `Not Author` (stopped after turn 4, exit 0, 0 problems, 0 warnings, 0 violations)

For comparison on local Mac (Apple Metal, `test-real-01`, 4 technical `Author` answers): `start` 67.46s, `suggest` max 6.03s, `record` max 8.74s, `report` 8.29s, exit 0, 0 violations.

## GPU VRAM

- Read with `nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -l 1` across all six candidate runs.
- Peak reported on a single GPU: **2,995 MiB (2.92 GiB)**.
- Since Kaggle's `T4 x2` session exposes two T4 GPUs, `n_gpu_layers=-1` can split the 4.1 GiB model across both cards. Even on a single 16 GB T4, the weights plus 4096-token KV cache stay well below the 16 GB limit.

## Checks Verified

- **Security:** `candidate_04` caught all 3 real injections (`commit d333fac`, `README.md:17`, `jotter/app.py:7`) with no duplicates. `candidate_05` (`window.prompt(...)`) had 0 false positives.
- **Failing build:** `candidate_06` (`emberkv`, `make` exit 2) completed cleanly with exit 0.
- **Ranking determinism:** Running `harness rank` twice on the 6 T4 runs produced identical `ranking.json` files (both exit 0).
- **Docker image:** Built `submission:latest` (`linux/amd64`, 7.91 GB) cleanly with the model downloaded and SHA256-verified at build time, `git safe.directory '*'` set, and verified offline container layout (`--network none`). Full `--gpus all` container execution still needs to be checked on a Linux host with Docker + NVIDIA Container Toolkit.
