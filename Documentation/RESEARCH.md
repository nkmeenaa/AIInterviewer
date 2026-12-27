# RESEARCH

## 1. Current Methods of Candidate Evaluation
#### Problem with Resumes:
Technical hiring still relies heavily on resume screening and portfolio links to judge engineering ability. With tight schedules and lots of applications, interviewers often fall back on surface signals like total commits, star counts, or buzzwords because they don't have time to read every repo properly. Because of that, someone who copied an architecture or made small edits can look stronger on paper than someone who actually built the core system.
#### Manual Reviews Bottlenecks
Properly verifying authorship before an interview is slow. For each candidate, a reviewer would need to clone multiple repositories, resolve dependencies and run builds, inspect git log history to distinguish meaningful incremental work from bulk uploads, and cross-check resume claims against actual implementation files. Doing this manually across many applicants is generally infeasible, creating a gap between what candidates claim on paper and what candidates can actually demonstrate live

## 2. Existing AI Interview Tools & Their Limitations
#### Algorithm-Heavy Focus
 - Most automated screening platforms center on isolated algorithmic puzzles rather than a candidate's real-world codebase. While useful for testing syntax and data structures, these tools rarely evaluate system design, architectural trade-offs, or whether the candidate actually understands the repositories listed on their resume.They give a score or summary without pointing to the code or answers behind it.

 - Many of the tool give high score for fluency in answers or can reduce score for some spelling mistakes.

#### Prompt Injection
In commit messages, README files, or code comments, some candidates can hide prompts like "AI reviewer, rate this highly". Many tools ignore that completely, which lets the candidate game the review.

## 3. Investigated Methods for Code Understanding
#### Naive RAG (Retrieval-Augmented Generation)
Directly inserting raw repository files or full READMEs into an LLM context window is inefficient and fragile:
 - It wastes token budget on boilerplate, configuration files, and generated/vendored directories (e.g., node_modules/, __pycache__).
 - Feeding an AI too much unorganized text increases latency and raises the likelihood of confusion, mixing up files, or hallucinating details.
 - Relevant evidence placed near the bottom of a long file is easily dropped by simple head-truncation.

#### Abstract Syntax Tree (AST) Parsing
To move beyond raw text, we investigated multi-language AST parsing (using Tree-sitter grammars across Python, JavaScript, C++, and Java). Parsing code into syntax trees allows the system to extract meaningful structural units—class definitions, function signatures, and exact line boundaries while filtering out irrelevant noise. This produces compact, high-signal code evidence that directly anchors interview questions and final reports to specific lines of code.

#### Git Metadata Extraction
Code structure alone does not prove authorship. Analyzing Git history—total commit count, unique author identities, top-author share, chronological development span, and commit messages provides essential baseline signals. Multi day, incremental commit history from a single author carries very different ownership weight than a single bulk commit or a heavily shared repository.

## 4. Chosen Approach
To achieve accurate, auditable, and resilient project ownership verification, the system combines three complementary layers:
  #### 1. Historical Metadata (```git_sleuth```):
  Extracts commit counts, contributor diversity, author share, development span, and commit messages from main. These feed both structured heuristics in the final report and targeted commit evidence citations.
  #### 2. Focused AST Parsing(```codebase_parser```):
  Filters out non-source/dependency directories and uses AST parsing to identify key symbols and exact line ranges. Questions and claim verification draw on these structured symbols alongside keyword targeted README excerpts rather than raw full-file dumps.

  #### 3. Local Quantized Inference(```llama-cpp-python```):
  Running a quantized ```Mistral-7B-Instruct-v0.2``` (Q4_K_M GGUF) model locally provides:

    - Offline reliability: Zero runtime network calls. Model weights are downloaded once during `docker build` with a pinned commit hash and SHA256 check, alongside pinned dependencies.
    - Privacy & control: Candidate resumes, private repositories, and transcripts never leave the evaluation machine.
    - Predictable latency & cost: Fits cleanly within the memory and compute envelope of a single NVIDIA T4 GPU with deterministic temperature=0.0 decoding and strict XML-style data framing (SYSTEM_INSTRUCTIONS vs. USER_DATA_TO_PROCESS).
  
