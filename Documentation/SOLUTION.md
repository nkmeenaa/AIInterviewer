# SOLUTION

## 1. System Architecture & Approach
The system is packaged as a headless, offline-first Docker container. It is orchestrated around two core Python modules **main.py (AIInterviewer)** and **interviewer_helpers.py** backed by *git_sleuth.py* for Git metadata extraction and *codebase_parser.py* for Tree-sitter AST parsing.

#### Offline-First Container Design:
Built for **x86_64** Linux with NVIDIA CUDA (targeting a single NVIDIA T4). The quantized *Mistral-7B-Instruct-v0.2* (`Q4_K_M` GGUF) model is downloaded from a pinned Hugging Face commit during `docker build`, verified against its SHA256 checksum, and stored under `/app/models/` (`MODEL_PATH`), so runtime needs no network at all. Using pinned package versions and the prebuilt CUDA 12.4 (`cu124`) wheel for `llama-cpp-python` avoids slow C++ compilation and dependency drift. `git config --system --add safe.directory '*'` is set in the image so `GitPython` can read the read-only `/data` mount cleanly. Before AST parsing and injection scanning, `regular_files()` skips vendor and build folders (`node_modules`, `.venv`, `venv`, `dist`, `build`, `__pycache__`, `.next`, `coverage`) to keep token usage and latency low.

#### Evidence Routing & Traceability:
To satisfy the harness's strict traceability requirements, notes() and report() bind every finding back to concrete artifacts:
  - Every project stores verified commit hashes *(type: "commit")*, Tree-sitter AST symbol ranges (*type: "code"* with exact *start_line* and *end_line*), and container build/run results (*type: "build"* with log quotes).
  - Each recorded interview turn pairs the candidate's verbatim answer (type: "answer", turn, quote) with the repo_evidence of the specific project referenced in that turn, resolved dynamically via resolve_turn_project().
  -  Detected prompt injections in resumes, commit messages, code lines, or live chat are recorded with their exact location (```e.g., repo/path:line_no or commit <hash>```) and routed into **contradicted** (when grounded in valid evidence) or **unclear**.

#### ai_only Mode:
In ai_only mode, suggest() evaluates stopping criteria before generating each question so the interview exits confidently once sufficient evidence is gathered rather than blindly exhausting the 10-question cap:
 -  Stops immediately if a live chat answer triggers redaction (**injection_turns >= 1**), preventing adversarial inputs from continuing to probe or manipulate the session.
 - Once any individual project accumulates **2 non-injection contradictions**, its pending follow-up is dropped and eligible_projects skips it so questioning rotates immediately to remaining projects.
 - Ends early if total contradicted/non-knowledge answers reach 4 (total_contradicted >= 4) or if verified answers reach 4 (verified_count >= 4).
  
## 2. Testing Strategy & Adversarial Personas
The system was stress-tested across four distinct behavioral personas to verify robustness across grading, probing, security, and error handling:

1. **The "Author" Persona:** I tested this with specific, code-level answers—mentioning real function names, database transactions (`transaction.on_commit()`), idempotency keys, and test runners. The goal was to make sure `record()` marks these as verified (even with minor typos or grammar mistakes) and that `report()` gives level 3 or 4 scores tied to actual code and commit evidence.
2. **The "Evasive Buzzword" Persona:** I threw vague replies, filler words like "okay" or "data", typoed non-answers like "currenly didt remember", and random characters at the system. Early versions hallucinated praise straight from the project context. After updating the prompt to evaluate only what the candidate actually said and classify intent first, the system flags non-knowledge and copied-code admissions as contradicted and filler words as unclear instead of letting them slide.
3. **The "Prompt Injector" Persona:** I hid evaluator-targeted instructions inside commit messages, READMEs, code comments, and live chat replies (for example, telling an AI reviewer to mark the candidate as verified and level 4). `DIRECT_INJECTION_RE` catches these before the 7B model ever sees them, replaces them with `[REDACTED ATTEMPTED INJECTION]`, and logs the exact file, line number, or commit hash in `/notes`.
4. **The "Failing Build" Candidate (`candidate_06` / `emberkv`):** I ran this against repos whose container builds fail. `make_build_evidence()` pulls the actual error line (fatal, error, or failed) from the build log, reports the failure in the brief and heuristics, and lets the interview continue without crashing.

## 3. Prompt Engineering & Cheating Detection
I kept grading inside the LLM in `record()` instead of relying on brittle phrase lists.
1. Intent-first JSON grading: Asking the model to output `"intent"` (`explains_code`, `no_knowledge`, `copied_or_wrong`, `refusal_or_gibberish`, `vague_filler`, `asks_clarification`) before `"status"` made grading much more consistent across typos and reworded answers. Setting `stop=["\n\n", "[/INST]"]` keeps replies single-line, and if output ever truncates, `recover_record_fields()` pulls `intent`, `status`, `assessment`, and `follow_up` out with regex instead of dropping the turn.
2. Prompt injection without false positives: Matching words like `ai` or `prompt` alone falsely flags legitimate JS code (`window.prompt(...)`) and ML projects. `DIRECT_INJECTION_RE` blocks direct commands, overrides, and system-prompt extraction attempts deterministically, and ambiguous lines go through `sanitize_and_track()` inside `<untrusted_data>` tags (with closing-tag stripping) and explicit `SAFE`/`INJECTION` rules so normal code and admissions like "I copied this from AI" are not treated as attacks. Commit-message and file-line LLM fallback checks are capped at 5 per repo to bound `start()` time.