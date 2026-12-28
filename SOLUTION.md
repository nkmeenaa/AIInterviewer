# SOLUTION

## 1. System Architecture and Approach

I built the system to run in a headless Docker container and work offline once the image is ready. `main.py` (`AIInterviewer`) and `interviewer_helpers.py` handle the interview flow. The other two modules do the repository work: `git_sleuth.py` collects Git history, and `codebase_parser.py` parses source code with Tree-sitter.

### Container and model

The image targets `x86_64` Linux with NVIDIA CUDA and a single NVIDIA T4. During `docker build`, it downloads the quantized `Mistral-7B-Instruct-v0.2` model (`Q4_K_M` GGUF) from a pinned Hugging Face commit, checks its SHA256 checksum, and stores it under `/app/models/` (`MODEL_PATH`). Once the image is built, the container runs without network access.

Pinned package versions and the prebuilt CUDA 12.4 (`cu124`) wheel for `llama-cpp-python` avoid compiling C++ dependencies during the build and reduce dependency drift. The image sets `git config --system --add safe.directory '*'` so GitPython can read the read-only `/data` mount. Before AST parsing or injection scanning, `regular_files()` skips vendor and build directories, including `node_modules`, `.venv`, `venv`, `dist`, `build`, `__pycache__`, `.next`, and `coverage`. This keeps the amount of code sent for analysis and the resulting latency down.

### Evidence and traceability

`notes()` and `report()` attach findings to repository or interview evidence:

- Each project stores verified commit hashes (`type: "commit"`), Tree-sitter symbol ranges (`type: "code"`, with exact `start_line` and `end_line`), and container build or run results (`type: "build"`, with log excerpts).
- Each interview turn stores the candidate’s verbatim answer (`type: "answer"`, `turn`, and `quote`) alongside `repo_evidence` from the project discussed. `resolve_turn_project()` selects that project.
- Prompt injections found in resumes, commit messages, source lines, or live chat are recorded with their location, such as `repo/path:line_no` or a commit hash.
- A `verified` or `contradicted` note needs evidence from both the candidate’s answer and the repository, such as code, a commit, or a build result. Repo-only and resume-only alerts, chat alerts about unlinked projects, and empty answers are marked `unclear`. This keeps harness warnings at zero.

### `ai_only` interview flow

Before generating each question, `suggest()` checks whether the interview should stop:

- A live chat prompt injection ends the interview immediately (`injection_turns >= 1`).
- If one project accumulates two non-injection contradictions, the system drops its pending follow-up and excludes it from `eligible_projects`. Questions then move to other projects.
- The interview ends when contradicted or non-knowledge answers reach four (`total_contradicted >= 4`) or verified answers reach four (`verified_count >= 4`).

`sanitize_and_track()` wraps untrusted text in `<untrusted_data>` tags after stripping fake closing tags. It treats ordinary code such as `window.prompt(...)` and candid statements such as “I copied this from AI” as safe. LLM security checks are capped at five calls per repository across commits and file lines.

strip_control_tokens() also removes ```[INST], [/INST], <</SYS>>, and </untrusted_data> ```tokens before text enters prompts, bcz they can break all the prompts security bcz `[INST]`/`[/INST]` are Mistral's prompt delimiters.

## 2. Testing Strategy and Adversarial Cases

For the latency report, I used a real resume with its full Git history. The first runs made it clear that the prompts needed to be smaller, so I tightened the token and character limits and excluded directories such as `node_modules` from AST parsing and injection scans. I also tried resumes with projects that had no linked Git repository. They stay `Inconclusive` with the resume claims attached, instead of causing missing-repository errors. I ran `rank()` across several candidate reports too, checking that verified `Author` verdicts and evidence-backed `job_fit` scores rank ahead of `Inconclusive` and `Not Author` candidates.

I tested four interview personas:

1. **Author:** I gave specific answers that mentioned real function names, database transactions, idempotency keys, and test runners. I wanted to see whether `record()` would still verify a sound answer with a typo or grammar mistake, and whether `report()` would tie level 3 or 4 scores to code and commit evidence.
2. **Evasive buzzword user:** I tried vague replies, filler such as “okay” or “data,” misspelled non-answers such as “currenly didt remember,” and random characters. Early on, the model sometimes repeated praise from the project context instead of judging the reply. I changed the prompt to look at the candidate’s answer first and classify intent before comparing it with the evidence. After that, non-knowledge answers and copied-code admissions were marked contradicted; filler stayed unclear.
3. **Prompt injector:** I placed evaluator-directed instructions in commit messages, READMEs, code comments, and live chat. Some asked the AI reviewer to mark the candidate verified and assign level 4. `DIRECT_INJECTION_RE` catches these before the 7B model sees them, replaces them with `[REDACTED ATTEMPTED INJECTION]`, and records the file, line, or commit hash in `/notes`. If a candidate puts an injection in an answer, the interviewer sees it in Notes and `ai_only` mode ends the interview immediately.
4. **Failing build (`candidate_06` / `emberkv`):** I tested repositories that fail during the container build. `make_build_evidence()` pulls an error line containing `fatal`, `error`, or `failed` from the log and adds it to the brief and heuristics. The interview can still continue.

Other checks included:

- **False-positive regression:** `window.prompt(...)` in `candidate_05` / `sprint-board` went from a false alert to zero alerts.
- **Kaggle NVIDIA T4 benchmark:** - All 8 unit tests passed(i add 2 more testing latency report and for checking against the attack),  Seven candidates, the repro run, and two ranking runs finished with zero problems, warnings, violations, prompt leaks, or non-question follow-ups. Startup took 12.84–21.20 seconds, suggest() peaked at 2.38 seconds, record() at 3.99 seconds, and report() at 2.33 seconds. Peak RAM was 4.46 GiB and peak VRAM was 2,995 MiB per GPU.
- **Docker and offline layout:** The `linux/amd64` image (7.91 GB) built with SHA256-verified model weights. I checked its layout with `--network none` and verified the Git `safe.directory` setting.

## 3. Results and Known Gaps

### Results

- Harness format, evidence, and timing checks exited with code 0, including for failing-build repositories such as `candidate_06` / `emberkv`.
- In `ai_only` mode, early stopping worked for one prompt injection, two contradictions in a project, or four total contradicted or verified turns.
- Intent-first grading in `record()` handled typos and ignored grammar mistakes while assessing what the candidate knew.
- notes() binds evidence consistently in both directions. The harness reported zero warnings across all runs.

### Known gaps

- Large or monolithic files can be truncated: `readme_text` is limited to 12,000 characters and `detail_context` to 600 characters inside `n_ctx=4096`. Important evidence may fall outside those limits.
- AST coverage is limited for analytics, SQL, and other non-code repositories. The parser currently supports Python (`.py`), JavaScript (`.js`, `.jsx`), Java (`.java`), and C++ (`.cpp`, `.cc`, `.h`, `.hpp`).
- If both `llm_json()` and `recover_record_fields()` fail, the system falls back to `unclear`.
- Four contradicted turns force a `Not Author` result only when contradicted turns outnumber verified turns. This prevents an equal number of strong answers from being overridden. (The implementation variable is `contradicted_turns`; the comparison is against verified turns.)
- When a candidate skips a question, gives no answer, or responds with a placeholder, for now i uses a generic follow-up such as “Could you explain how that part works?” It asks at most one follow-up per main question.
- During test i notice that in copilot mode, marking a differnet new question asked can cause system to suggest the skipped symbol again.
- A full `docker run --gpus all` test has not yet run on a physical Linux host with an NVIDIA GPU.

## 4. Heuristics and Ranking

The interview caps are intended to cover ownership, understanding, design reasoning, and job fit within the available time:

- `QUESTION_LIMIT = 10` and `AI_ONLY_QUESTIONS = 10` set the question limits, including follow-ups.
- Two non-injection contradictions in one project stop questions about that project and rotate to another.
- Four verified or contradicted turns, or one live chat injection, can end the interview early.
- An `Author` verdict requires at least two verified turns. When `turn_count >= 6`, it also requires verified answers in at least two areas. This keeps a clean README alone from earning a high ownership result.

Candidates are sorted by `(verdict_score, -author_projects, -job_fit_points, -skill_points, alert_count, -job_fit, candidate)`. When earlier fields tie, verified skill points and prompt-injection alerts are considered before the LLM’s `job_fit` score. The report flags any detected injection (threshold: `0`); detections come from the two-stage regex and LLM scanner.

`report["heuristics"]` includes these repository signals:

- **Commit count >= 3:** indicates incremental history rather than a single bulk upload.
- **Contributor count <= 1 or > 1:** distinguishes solo repositories from multi-author work, where individual ownership needs closer review.
- **Commit span >= 1 day:** distinguishes multi-day development from same-day or bulk commits.
- **Build and run (`build=success`, `run=0`):** records whether the container build and run passed.
- **Injection scan limits (`max_commit_llm_checks = 5`, `max_llm_checks_per_repo = 5`):** limit LLM checks on large repositories. `DIRECT_INJECTION_RE` still scans for obvious attacks without LLM calls.

## 5. Possible Follow-up Work

Right now, `suggest()` rotates through AST symbols using their names, parameters, and filenames. It gets up to 280 characters of the focus symbol’s code, plus compact summaries of earlier questions and assessments capped at 520 characters. `record()` gets up to 450 characters of relevant code.

The next useful additions would be longer function bodies (for example, a 35-plus-line function like `read_trace`), call graphs across files, and commit diffs. I’d also pass exact scored and unscored requirement names into `rank()`, so it doesn’t have to infer which requirement is null.
