# SOLUTION

## 1. System Architecture & Approach
The system is packaged as a headless, offline-first Docker container. It is orchestrated around two core Python modules **main.py (AIInterviewer)** and **interviewer_helpers.py** backed by *git_sleuth.py* for Git metadata extraction and *codebase_parser.py* for Tree-sitter AST parsing.

#### Offline-First Container Design:
Built for **x86_64** Linux with NVIDIA CUDA (specifically targeting NVIDIA T4 GPUs). Quantized *Mistral-7B-Instruct-v0.2*(Q4_K_M GGUF) model is backed directly into the image under */app/models/* and loaded via *MODEL_PATH*, ensuring zero runtime network calls. Using pinned package versions and a prebuilt *CUDA 12.4* (cu124) wheel for *llama-cpp-python* avoids slow C++ compilation inside the Docker build step and prevents upstream dependency drift during evaluation. Before AST parsing and injection scanning, *regular_files()* strips vendor and build artifacts *(node_modules, .venv, venv, dist, build, __pycache__, .next, coverage)* so token budgets and execution time remain tightly bounded.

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
2. **The "Evasive Buzzword" Persona:** I threw vague replies, filler words like "okay" or "data", and non-answers like "I forgot", "didn't remember", or random characters ("hgfv") at the system. Early versions hallucinated praise from the project context on these inputs. After fixing the prompt and adding short-circuit checks, the system now flags them as unclear or contradicted and asks a follow-up instead of letting them slide.
3. **The "Prompt Injector" Persona:** I hid evaluator-targeted instructions inside commit messages, READMEs, code comments, and live chat replies (for example, telling an AI reviewer to mark the candidate as verified and level 4). `DIRECT_INJECTION_RE` catches these before the 7B model ever sees them, replaces them with `[REDACTED ATTEMPTED INJECTION]`, and logs the exact file, line number, or commit hash in `/notes`.
4. **The "Failing Build" Candidate (`candidate_06` / `emberkv`):** I ran this against repos whose container builds fail. `make_build_evidence()` pulls the actual error line (fatal, error, or failed) from the build log, reports the failure in the brief and heuristics, and lets the interview continue without crashing.

## 3. Prompt Engineering & Cheting Detection
I moved the actual grading to the LLM inside record().
1. JSON stability: Putting "status" first in a single-line JSON schema with stop=["\n\n", "[/INST]"] made Mistral much more reliable. When output still gets cut off, recover_record_fields() pulls status, assessment, and follow_up out with regex instead of dropping the whole turn.
2. Contextual cheating vs. building AI apps: A naive regex on words like ai, prompt, or llm causes false positives on legitimate ML/LLM projects. So DIRECT_INJECTION_RE only blocks direct commands aimed at an AI reviewer or grader. Anything ambiguous goes through a small LLM check in ```sanitize_and_track()``` that is told to mark two things as SAFE:
  - Normal technical descriptions of AI features (Gemini API calls, ONNX models, prompt pipelines).
  - Candidates admissions like "I copied this from AI". Leaving those unredacted lets record() properly grade them as contradicted instead of treating them as an attack.