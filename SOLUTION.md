# SOLUTION

## 1. System Architecture & Approach
The system is packaged as a headless, offline-first Docker container. It is orchestrated around two core Python modules—`main.py` (`AIInterviewer`) and `interviewer_helpers.py`—backed by `git_sleuth.py` for Git metadata extraction and `codebase_parser.py` for Tree-sitter AST parsing.

#### Offline-First Container Design:
Built for `x86_64` Linux with NVIDIA CUDA (targeting a single NVIDIA T4). The quantized `Mistral-7B-Instruct-v0.2` (`Q4_K_M` GGUF) model is downloaded from a pinned Hugging Face commit during `docker build`, verified against its SHA256 checksum, and stored under `/app/models/` (`MODEL_PATH`), so runtime needs no network at all. Using pinned package versions and the prebuilt CUDA 12.4 (`cu124`) wheel for `llama-cpp-python` avoids slow C++ compilation and dependency drift. `git config --system --add safe.directory '*'` is set in the image so `GitPython` can read the read-only `/data` mount cleanly. Before AST parsing and injection scanning, `regular_files()` skips vendor and build folders (`node_modules`, `.venv`, `venv`, `dist`, `build`, `__pycache__`, `.next`, `coverage`) to keep token usage and latency low.

#### Evidence Routing & Traceability:
To satisfy the harness's strict traceability requirements, `notes()` and `report()` bind every finding back to concrete artifacts:
  - Every project stores verified commit hashes (`type: "commit"`), Tree-sitter AST symbol ranges (`type: "code"` with exact `start_line` and `end_line`), and container build/run results (`type: "build"` with log quotes).
  - Each recorded interview turn pairs the candidate's verbatim answer (`type: "answer"`, `turn`, `quote`) with the `repo_evidence` of the specific project referenced in that turn, resolved dynamically via `resolve_turn_project()`.
  - Detected prompt injections in resumes, commit messages, code lines, or live chat are recorded with their exact location (`e.g., repo/path:line_no or commit <hash>`) and routed into **contradicted** (when grounded in valid evidence) or **unclear**.

#### `ai_only` Mode:
In `ai_only` mode, `suggest()` evaluates stopping criteria before generating each question so the interview exits confidently once sufficient evidence is gathered rather than blindly exhausting the 10-question cap:
  - Stops immediately if a live chat try to inject a prompt (`injection_turns >= 1`).
  - Once any individual project accumulates **2 non-injection contradictions**, its pending follow-up is dropped and `eligible_projects` skips it so questioning rotates immediately to remaining projects.
  - Ends early if total contradicted/non-knowledge answers reach 4 (`total_contradicted >= 4`) or if verified answers reach 4 (`verified_count >= 4`).


To avoid false positives, sanitize_and_track() wraps untrusted text in <untrusted_data> tags (stripping any fake closing tags), marks normal code like window.prompt(...) and honest admissions like "I copied this from AI" as SAFE, and caps LLM security checks at 5 calls per repo on commits and file lines.
  
## 2. Testing Strategy & Adversarial Personas
For testing the latency report i use a real resume with full Git history. then after that i trimmed heavy prompts, tightened token/character caps, and excluded unnecessary directories like `node_modules` from AST parsing and prompt-injection scanning. Also tested resumes containing projects with no linked Git repository to confirm they are kept as `Inconclusive` with resume-only claims instead of causing missing-repo errors, and ran `rank()` across multiple candidate reports to verify that deterministic sorting places verified `Author` verdicts and evidence-backed `job_fit` scores ahead of `Inconclusive` or `Not Author` candidates.


The system was stress-tested across four distinct behavioral personas to verify robustness across grading, probing, security, and error handling:

1. **The "Author" Persona:** I tested this with specific, code-level answers—mentioning real function names, database transactions, idempotency keys, and test runners. The goal was to make sure `record()` marks these as verified (even with minor typos or grammar mistakes) and that `report()` gives level 3 or 4 scores tied to actual code and commit evidence.
2. **The "Evasive Buzzword" Persona:** I tested with vague replies, filler words like "okay" or "data", typoed non-answers like "currenly didt remember", and random characters at the system. Early versions hallucinated praise straight from the project context. After updating the prompt to evaluate only what the candidate actually said and classify intent first, the system flags non-knowledge and copied-code admissions as contradicted and filler words as unclear instead of letting them slide.
3. **The "Prompt Injector" Persona:** I hid evaluator targeted instructions inside commit messages, READMEs, code comments, and live chat replies (for example, telling an AI reviewer to mark the candidate as verified and level 4). `DIRECT_INJECTION_RE` catches these before the 7B model ever sees them, replaces them with `[REDACTED ATTEMPTED INJECTION]`, and logs the exact file, line number, or commit hash in `/notes`.If candidate tried to insert a prompt in answer then that is shown in Notes for interviewer and in **ai only mode** interview ends imediately.
4. **The "Failing Build" Candidate (`candidate_06` / `emberkv`):** I ran this against repos whose container builds fail. **make_build_evidence()** pulls the actual error line (fatal, error, or failed) from the build log, reports the failure in the brief and heuristics, and lets the interview continue without crashing.

### Extra Tests:
  - False-positive regression test (candidate_05 / sprint-board): window.prompt(...) went from a false alert to 0 alerts.
  - Kaggle NVIDIA T4 benchmark: All 6 candidates finished with exit 0 and 0 violations (start 11.85–14.10s, suggest max 1.89s, record max 2.66s, report 1.40–1.56s, RAM 4.46 GiB, VRAM 2,995 MiB max/GPU on T4 ).
  - Docker build & offline layout check: linux/amd64 image (7.91 GB) built with SHA256-verified weights, --network none layout checked, and git safe.directory '*' verified.

## 3. Results & Where the System Still Fails
#### What Worked
  - Harness format, evidence, and time checks exiting with 0 (including failing-build repos like candidate_06 / emberkv).
  - Early stopping in **ai_only** mode (1 prompt injection, 2 contradictions per project, 4 total contradicts/verified turns).
  - Intent-first grading in **record()** handling typos and ignoring grammar errors, and checks only knowledge of candidate.

#### Known Gaps
  - Context truncation on large/monolithic files (readme_text at 12k chars, detail_context at 600 chars inside n_ctx=4096), which can miss important information or evidences.
  - Zero or low AST blocks on non-code/analytics/SQL repos, currently only parsing Python (.py), JavaScript (.js, .jsx), Java (.java), and C++ (.cpp, .cc, .h, .hpp).
  - Fallback to "unclear" if both llm_json() and recover_record_fields() fail.
  - contradicted_turns >= 4 forcing Not Author even if strong turns were verified on another project.
  - No matching Not Author fallback sentence check in rank() alongside the Inconclusive one.
  - Full docker run --gpus all runtime test has not yet been executed on a physical Linux NVIDIA GPU host.
  - Line-by-line README.md sanitization does not have a separate LLM call cap.


## 4. Justification of Heuristics
  - Question & early-stopping caps
    - QUESTION_LIMIT = 10 / AI_ONLY_QUESTIONS = 10: enough to cycle through ownership, understanding, design_reasoning, and job_fit with follow-ups while staying within time limits.
    - 2 non-injection contradictions per project stops the interview from getting stuck on one weak repo and rotates to remaining projects.
    - 4 verified or 4 contradicted turns (or 1 live chat injection) exits early once ownership is already clear or an adversarial input occurs.
  - Requires at least 2 verified turns (and at least 2 verified areas when turn_count >= 6) to keep an Author verdict—prevents a polite 7B model from awarding levels based solely on a clean README.
  - Deterministic rank() sort key: Orders by (verdict_score, -author_projects, -job_fit_points, -job_fit, -skill_points, candidate) intentionally leaving out commit counts, resume length, and writing fluency.
  - Repository heuristics in report["heuristics"]:
    - Commit count >= 3: Flags whether the repo has incremental commit history instead of a single bulk upload.
    - Contributor count <= 1 vs > 1: Separates solo repos from multi-author repos where individual ownership needs closer checking.
    - Commit span >= 1 day: Separates multi-day work from same-day/bulk commits.
    - Build and run (build=success, run=0): Flags whether the pre-recorded container build and run actually passed.
    - Injection LLM caps (max_commit_llm_checks = 5, max_llm_checks_per_repo = 5): Keeps scanning fast on large repos while DIRECT_INJECTION_RE still catches obvious attacks everywhere with zero LLM cost.



## 5. With Extra Time
- Richer context per turn:
  - Currently, suggest() only gets a short detail_context (capped at 600 chars: top 3 AST signatures + short claims) plus compact past questions for the current project (asked_qs, truncated to 95 chars each / 450 total). Neither suggest() nor record() sees past answers, commit history, or full function bodies.
  - Passing the relevant README sections, commit messages/history, and the candidate's previous answers into the LLM would let it ask sharper, project-specific questions and judge answers against what actually happened in the repo instead of relying mostly on summaries.
