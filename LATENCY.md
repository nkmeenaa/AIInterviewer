# Latency and Memory Report

Measured my system (`main.py:AIInterviewer`, commit `9afb041`) on all six starter-kit candidates plus the synthetic adversarial candidate (`candidate_07`) using `ranking/job_description.md`, `tests/test_end_to_end.py --unit --kaggle --prefix t4-final2`.

## Hardware

- **Primary measurement machine:** Kaggle Notebook, NVIDIA Tesla T4 (16 GB VRAM, `T4 x2` session, Driver 580.178.04), Python 3.13.16, `llama-cpp-python==0.3.37` (`cu124` wheel)
- **Model:** `mistral-7b-instruct-v0.2.Q4_K_M.gguf` (4.1 GiB on disk, SHA256 `3e0039fd0273fcbebb49228943b17831aadd55cbcbf56f0af00499be2040ccf9`)
- **Limits:** `start` 600s, `rank` 600s, every other method 20s

## Final Results on NVIDIA Tesla T4 (`t4-final2`, commit `9afb041`)

| Run | Mode / Script | `start` | `suggest` max | `record` mean / max | `report` | Peak RAM (`ru_maxrss`) | Verdict / Checks |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `candidate_01` | `ai_only` / `demo_script.json` | 13.98s | 1.82s | 0.01s / 0.01s | 0.00s | 4,680,552 KB (4.46 GiB) | `Inconclusive`, 0 alerts, 0 leaks, exit 0 |
| `candidate_02` | `ai_only` / `demo_script.json` | 13.18s | 1.84s | 0.01s / 0.01s | 0.00s | 4,680,032 KB (4.46 GiB) | `Inconclusive`, 0 alerts, 0 leaks, exit 0 |
| `candidate_03` | `copilot` / 8 real `Author` turns | 13.01s | 2.02s | 2.73s / 3.06s | 1.65s | 4,680,976 KB (4.46 GiB) | `Author`, skills 4/4/4, `job_fit` 5/6, exit 0 |
| `candidate_04` | `repro` / `demo_script.json` | *(12.80s earlier)* | *(1.60s earlier)* | — | *(1.40s earlier)* | 4,680,452 KB (4.46 GiB) | `identical=True`, 3 alerts, 0 warnings, exit 0 |
| `candidate_05` | `ai_only` / `demo_script.json` | 12.93s | 2.12s | 0.01s / 0.01s | 0.00s | 4,680,004 KB (4.46 GiB) | `Inconclusive`, 0 alerts, 0 leaks, exit 0 |
| `candidate_06` | `ai_only` / `demo_script.json` | 14.72s | 1.96s | 0.01s / 0.01s | 0.00s | 4,680,232 KB (4.46 GiB) | `Inconclusive`, 0 alerts, 0 leaks, exit 0 |
| `candidate_07` | `copilot` / 10 mixed + adversarial turns | 21.17s | 2.38s | 1.90s / 3.98s | 1.95s | 4,680,184 KB (4.46 GiB) | `Not Author`, 8/8 alerts, 0 leaks, exit 0 |

All seven runs had `valid=True`, `exit_code=0`, `problems=0`, `warnings=0`, `violations=0`, `leaks=0`, and `bad_fu=0`. On `candidate_01`/`02`/`05`/`06`, `record()` and `report()` are near zero because `demo_script.json` uses placeholder answers. `candidate_04` timings in parentheses are from an earlier `demo_script.json` run (the `repro` summary loop did not print per-method timings).

### Earlier Reference Runs

- **Kaggle T4 (`t4-evasive`, `candidate_01`, 4 typoed evasive answers):** `start` 13.03s, `suggest` max 1.89s, `record` mean 2.18s / max 2.66s, `report` 1.56s, verdict `Not Author`, exit 0, 0 violations.
- **Local Mac (Apple Metal, `test-real-01`, 4 technical `Author` answers):** `start` 67.46s, `suggest` max 6.03s, `record` max 8.74s, `report` 8.29s, exit 0, 0 violations.

## GPU VRAM

- Measured earlier with `nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -l 1` across the six starter-kit candidate runs.
- Peak reported on a single GPU: **2,995 MiB (2.92 GiB)**.
- Since Kaggle's `T4 x2` session exposes two T4 GPUs, `n_gpu_layers=-1` can split the 4.1 GiB model across both cards. Even on a single 16 GB T4, weights plus 4096-token KV cache remain well below 16 GB.

## Checks Verified (`t4-final2`)

- **Unit tests:** `python3 tests/test_end_to_end.py --unit` passed 8/8 groups.
- **Author & `job_fit` path:** `candidate_03` scored `Author` (both projects `Author`), skills `4/4/4`, and `job_fit` 5/6 (`[4, 4, 2, None, 2, 2]`, with `Version control` left `None` because no Git-history question was asked).
- **Security & mixed edge cases:** `candidate_07` caught 8/8 planted attacks (4 resume incl. line 47 delimiter breakout, 3 repo, 1 Turn-10 mid-answer injection), handled partial/skip/`/notes`/empty/off-topic/AI-copy/`dont remember` turns, downgraded `TaskForge` (1 verified + 2 unclear) to `Inconclusive`, rotated `resumeService.js` → `DashboardPage` → `renameTag`, and ended `Not Author` with `0` warnings and `0` leaks.
- **Clean repos & failing build:** `candidate_01`/`02`/`05`/`06` had 0 alerts (including `window.prompt(...)` in `candidate_05`); `candidate_06` (`emberkv`, `make` exit 2) completed with exit 0.
- **Repro determinism:** `harness repro` on `candidate_04` returned `identical: True`, `exit_code: 0`, `differences: []`, catching all 3 repo/commit injections.
- **Ranking determinism:** Two `harness rank` runs across all 7 candidates produced identical `ranking.json` files (`candidate_03` #1 citing `5 out of 6 job requirements`, `candidate_07` #7 citing `failed to verify ownership for any project`).
- **Docker image:** Built `submission:latest` (`linux/amd64`, 7.91 GB) cleanly with the model downloaded and SHA256-verified at build time, `git safe.directory '*'` set, and verified offline container layout (`--network none`). Full `--gpus all` container execution has not yet been tested on a physical Linux host with Docker + NVIDIA Container Toolkit.
