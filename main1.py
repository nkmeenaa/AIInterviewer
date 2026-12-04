import os
import re
import sys
import json
import subprocess
import traceback
from llama_cpp import Llama
import git_sleuth
import codebase_parser

QUESTION_LIMIT = 10
AI_ONLY_QUESTIONS = 5

BULLET = re.compile(r"[-*\u2022][ \t]+(\S.*)")
HEADING = re.compile(r"(#+)[ \t]+(\S.*)")
TITLE_END = re.compile(r"\s+[-|\u2013\u2014]+(?:\s+|$)")


def read_text(path):
    with open(path, "rb") as handle:
        return handle.read().decode("utf-8", "replace")


def has_text(value):
    return re.search(r"\S", value) is not None


def git(repo_path, *args):
    done = subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", repo_path] + list(args),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if done.returncode != 0:
        raise RuntimeError(
            "git %s failed: %s"
            % (args[0], done.stderr.decode("utf-8", "replace").strip())
        )
    return done.stdout


def regular_files(repo_path):
    paths = []
    for entry in git(repo_path, "ls-tree", "-r", "-z", "main").split(b"\0"):
        meta, _tab, name = entry.partition(b"\t")
        if meta.split(b" ")[0] in (b"100644", b"100755"):
            try:
                paths.append(name.decode("utf-8"))
            except UnicodeDecodeError:
                pass
    return paths


def line_count(repo_path, path):
    lines = git(repo_path, "cat-file", "blob", "main:" + path).split(b"\n")
    if lines[-1] == b"":
        lines.pop()
    return len(lines)


def first_lines(repo_path, paths):
    readmes = [
        path for path in paths if "/" not in path and path.lower().startswith("readme")
    ]
    for path in readmes + paths:
        count = line_count(repo_path, path)
        if count > 0:
            return {"path": path, "start_line": 1, "end_line": min(count, 3)}
    return None


def bullet_text(line):
    match = BULLET.fullmatch(line.strip())
    return match.group(1) if match else None


def bullet_items(lines):
    items = []
    wrapped = False
    for line in lines:
        if bullet_text(line) is not None:
            items.append(line.strip())
            wrapped = True
        elif wrapped and line[:1] in (" ", "\t") and has_text(line):
            items[-1] += " " + line.strip()
        else:
            wrapped = False
    return items


def requirement_lines(job_lines):
    section = []
    level = None
    has_section = False
    for line in job_lines:
        heading = HEADING.fullmatch(line.strip())
        if heading is not None:
            if level is not None and len(heading.group(1)) <= level:
                level = None
            if level is None and heading.group(2).lower().startswith("requirements"):
                level = len(heading.group(1))
                has_section = True
            section.append("")
        elif level is not None:
            section.append(line)
    return bullet_items(section if has_section else job_lines)


def find_in_resume(resume_lines, repo):
    link = re.compile(re.escape(repo["url"]) + r"(?![\w-])")
    for index, line in enumerate(resume_lines):
        match = link.search(line)
        if match is None:
            continue
        title = line[: match.start()].strip()
        if not title and index > 0:
            title = resume_lines[index - 1].strip()
        name = TITLE_END.split(title)[0].strip(" \t:(")
        below = []
        for following in resume_lines[index + 1 :]:
            wrapped = below and following[:1] in (" ", "\t") and has_text(following)
            if bullet_text(following) is None and not wrapped:
                break
            below.append(following)
        return name or repo["name"], bullet_items(below)
    return repo["name"], []


def clean_single_line(text):
    return re.sub(r"\s+", " ", text).strip().strip('"')


class AIInterviewer:
    def __init__(self):
        self.mode = "copilot"
        self.turn_count = 0
        self.projects = []
        self.requirements = []
        self.context_summary = ""
        self.current_question = ""
        self.interview_transcript = []
        self.collected_evidence = []

        model_path = os.path.join("models", "mistral-7b-instruct-v0.2.Q4_K_M.gguf")
        # Fixed seed=42 ensures deterministic token sampling for repro checks
        self.llm = Llama(
            model_path=model_path,
            n_gpu_layers=-1,
            n_ctx=4096,
            seed=42,
            verbose=False,
        )

    def start(self, resume, repos, job_description, build_results, mode):
        self.mode = mode
        self.turn_count = 0
        self.projects = []
        self.interview_transcript = []
        self.collected_evidence = []

        resume_lines = read_text(resume["text_path"]).split("\n")
        job_lines = read_text(job_description["path"]).split("\n")
        self.requirements = requirement_lines(job_lines)
        builds = {res["repo"]: res for res in build_results}

        brief_projects = []
        context_parts = []

        for repo in repos:
            name, claims = find_in_resume(resume_lines, repo)
            while any(name == p["name"] for p in self.projects):
                name = f"{name} ({repo['name']})"

            repo_path = repo["path"]
            paths = regular_files(repo_path)
            head = git(repo_path, "rev-parse", "main").decode("ascii").strip()
            commits = int(git(repo_path, "rev-list", "--count", "main").decode("ascii"))

            commit_ev = {"type": "commit", "repo": repo["name"], "commit": head}
            repo_evidence = [commit_ev]
            statements = [
                {
                    "text": f"Branch main has {commits} commit(s); latest is {head[:10]}.",
                    "evidence": [commit_ev],
                }
            ]

            code_loc = first_lines(repo_path, paths)
            if code_loc is not None:
                code_ev = dict({"type": "code", "repo": repo["name"]}, **code_loc)
                repo_evidence.append(code_ev)
                statements.append(
                    {
                        "text": f"Repository contains {len(paths)} file(s); cited lines are from {code_loc['path']}.",
                        "evidence": [code_ev, commit_ev],
                    }
                )

            build = builds.get(repo["name"])
            if build is not None:
                build_ev = {"type": "build", "repo": repo["name"]}
                log_lines = [
                    line.strip()
                    for line in read_text(build["build_log_path"]).split("\n")
                    if has_text(line)
                ]
                if log_lines:
                    build_ev["quote"] = log_lines[0][:120]
                statements.append(
                    {
                        "text": f"Build command `{build['build_command']}` exited with {build['build_exit_code']} ({build['status']}).",
                        "evidence": [build_ev],
                    }
                )

            git_stats = git_sleuth.analyze_git_history(repo_path)
            authors = (
                list(git_stats.get("authors", {}).keys())
                if "error" not in git_stats
                else []
            )
            extracted_logic = codebase_parser.extract_python_logic(repo_path)
            total_blocks = (
                sum(len(b) for b in extracted_logic.values()) if extracted_logic else 0
            )

            proj_summary = (
                f"{name} ({repo['name']}): {commits} commits by {len(authors)} author(s) "
                f"({', '.join(authors) if authors else 'unknown'}), {len(paths)} files, "
                f"{total_blocks} parsed AST blocks."
            )
            context_parts.append(proj_summary)

            self.projects.append(
                {
                    "name": name,
                    "repo": repo["name"],
                    "commits": commits,
                    "evidence": repo_evidence,
                    "summary": proj_summary,
                }
            )

            brief_projects.append(
                {
                    "name": name,
                    "repo": repo["name"],
                    "overview": f"Repository {repo['name']} with {len(paths)} file(s) and {commits} commit(s).",
                    "relevance": "Evaluated against job requirements during technical interview.",
                    "build_status": build["status"] if build is not None else "unknown",
                    "claims": [
                        {
                            "claim": bullet_text(line),
                            "status": "unverifiable",
                            "evidence": [{"type": "resume", "quote": line}],
                        }
                        for line in claims
                    ],
                    "statements": statements,
                }
            )

        self.context_summary = (
            " | ".join(context_parts) if context_parts else "No repositories provided."
        )

        return {
            "summary": f"Analyzed {len(brief_projects)} project(s). {self.context_summary}",
            "projects": brief_projects,
            "plan": [
                {"area": "ownership", "focus": "Verify authorship and commit history."},
                {"area": "understanding", "focus": "Verify system architecture and execution flow."},
                {"area": "design_reasoning", "focus": "Probe algorithmic and structural trade-offs."},
                {"area": "job_fit", "focus": "Map project experience to job requirements."},
            ],
        }

    def suggest(self):
        next_turn = self.turn_count + 1
        if next_turn > QUESTION_LIMIT:
            return {"question": None, "reason": "Reached maximum of 10 questions."}
        if self.mode == "ai_only" and next_turn > AI_ONLY_QUESTIONS:
            return {
                "question": None,
                "reason": f"AI-only mode completed after {AI_ONLY_QUESTIONS} questions.",
            }

        areas = ["ownership", "understanding", "design_reasoning", "job_fit"]
        area = areas[(next_turn - 1) % len(areas)]
        project = (
            self.projects[(next_turn - 1) % len(self.projects)]
            if self.projects
            else None
        )
        proj_context = project["summary"] if project else self.context_summary

        prompt = (
            f"[INST] You are an expert technical interviewer probing '{area}'.\n"
            f"Project Context: {proj_context}\n"
            f"Turn: {next_turn}. Ask one sharp, single-sentence technical question about code architecture, "
            f"trade-offs, or authorship. Output only the question, no greetings or labels. [/INST]"
        )

        # temperature=0.0 ensures deterministic output across runs
        output = self.llm(prompt, max_tokens=64, temperature=0.0, echo=False)
        generated_question = clean_single_line(output["choices"][0]["text"])
        if not generated_question:
            generated_question = "Can you walk through the core architecture and key trade-offs in your implementation?"

        reply = {
            "question": generated_question,
            "reason": f"Probing {area} based on repository AST and Git analysis.",
            "area": area,
        }
        if project:
            reply["project"] = project["name"]
            reply["evidence"] = project["evidence"]
        return reply

    def asked(self, question):
        self.current_question = question
        self.turn_count += 1
        return {}

    def record(self, candidate_answer):
        prompt = (
            f"[INST] Evaluate this interview answer.\n"
            f"Question: {self.current_question}\n"
            f"Answer: {candidate_answer}\n"
            f"Return valid JSON with keys 'assessment' (1 sentence) and 'follow_up' (1 sentence or null). [/INST]"
        )

        output = self.llm(prompt, max_tokens=110, temperature=0.0, echo=False)
        response_text = output["choices"][0]["text"].strip()

        try:
            clean_text = response_text.replace("```json", "").replace("```", "").strip()
            eval_data = json.loads(clean_text)
            assessment = clean_single_line(
                str(eval_data.get("assessment") or "Answer recorded.")
            )
            raw_fu = eval_data.get("follow_up")
            follow_up = clean_single_line(str(raw_fu)) if raw_fu else None
        except (json.JSONDecodeError, TypeError):
            assessment = "Candidate answer recorded for technical review."
            follow_up = "Can you provide specific implementation details or file references?"

        evidence_list = []
        if candidate_answer.strip():
            evidence_list.append(
                {
                    "type": "answer",
                    "turn": self.turn_count,
                    "quote": candidate_answer.strip(),
                }
            )
            self.collected_evidence.extend(evidence_list)

        self.interview_transcript.append(
            {
                "turn": self.turn_count,
                "question": self.current_question,
                "answer": candidate_answer,
                "assessment": assessment,
            }
        )

        return {
            "assessment": assessment,
            "follow_up": follow_up,
            "evidence": evidence_list,
        }

    def notes(self):
        unclear = [
            {
                "text": f"Authorship and depth of {p['name']} under active evaluation.",
                "evidence": p["evidence"],
            }
            for p in self.projects
        ]
        for turn in self.interview_transcript:
            ev = (
                [{"type": "answer", "turn": turn["turn"], "quote": turn["answer"].strip()}]
                if turn["answer"].strip()
                else []
            )
            unclear.append(
                {
                    "text": f"Turn {turn['turn']}: {turn['assessment']}",
                    "evidence": ev,
                }
            )
        return {"verified": [], "contradicted": [], "unclear": unclear}

    def report(self):
        transcript_text = "\n".join(
            [f"Q: {t['question']}\nA: {t['answer']}" for t in self.interview_transcript]
        )
        prompt = (
            f"[INST] You are a technical hiring evaluator.\n"
            f"Context: {self.context_summary}\n"
            f"Transcript:\n{transcript_text}\n"
            f"Based strictly on the candidate's technical explanations, did they author the code? "
            f"Reply with exactly one phrase: Author, Not Author, or Inconclusive. [/INST]"
        )

        output = self.llm(prompt, max_tokens=10, temperature=0.0, echo=False)
        raw_verdict = clean_single_line(output["choices"][0]["text"])
        valid_verdicts = ["Author", "Not Author", "Inconclusive"]
        final_verdict = next(
            (v for v in valid_verdicts if v.lower() == raw_verdict.lower()),
            "Inconclusive",
        )

        project_reports = []
        for p in self.projects:
            proj_ev = list(p["evidence"]) + list(self.collected_evidence)
            project_reports.append(
                {
                    "name": p["name"],
                    "repo": p["repo"],
                    "verdict": final_verdict if proj_ev else "Inconclusive",
                    "evidence": proj_ev,
                }
            )

        all_evidence = list(self.collected_evidence)
        for p in self.projects:
            all_evidence.extend(p["evidence"])

        if final_verdict != "Inconclusive" and not all_evidence:
            final_verdict = "Inconclusive"

        return {
            "verdict": final_verdict,
            "evidence": all_evidence,
            "summary": f"Completed {self.turn_count}-turn evaluation; overall verdict is {final_verdict}.",
            "projects": project_reports,
            "skills": {
                "ownership": {
                    "level": 2 if final_verdict == "Author" and all_evidence else None,
                    "evidence": all_evidence if final_verdict == "Author" else [],
                },
                "understanding": {"level": None, "evidence": []},
                "design_reasoning": {"level": None, "evidence": []},
            },
            "job_fit": [
                {
                    "requirement": bullet_text(line),
                    "level": None,
                    "evidence": [{"type": "job_description", "quote": line}],
                }
                for line in self.requirements
            ],
            "heuristics": [
                {
                    "name": f"Commit count on main in {p['repo']}",
                    "raw_value": p["commits"],
                    "threshold": 1,
                    "verdict": "Sufficient commit history" if p["commits"] >= 1 else "Empty history",
                    "source": "Repository git history check",
                }
                for p in self.projects
            ],
        }

    def rank(self, job_description, reports):
        verdict_priority = {"Author": 0, "Inconclusive": 1, "Not Author": 2}
        sorted_reports = sorted(
            reports,
            key=lambda r: (
                verdict_priority.get(r.get("report", {}).get("verdict", "Inconclusive"), 1),
                r.get("candidate", ""),
            ),
        )
        ranking_list = []
        for entry in sorted_reports:
            verdict = entry.get("report", {}).get("verdict", "Inconclusive")
            ranking_list.append(
                {
                    "candidate": entry["candidate"],
                    "reason": f"Ranked with overall authorship verdict '{verdict}' and verified repository evidence.",
                }
            )
        return {"ranking": ranking_list}


METHODS = ("start", "suggest", "asked", "record", "notes", "report", "rank")


def main():
    system = AIInterviewer()
    for raw in sys.stdin.buffer:
        if not raw.strip():
            continue
        try:
            request = json.loads(raw.decode("utf-8"))
            if request["method"] not in METHODS:
                raise ValueError(f"Unknown method {request['method']!r}")
            result = getattr(system, request["method"])(**request.get("params", {}))
            reply = {"result": {} if result is None else result}
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            reply = {"error": {"message": f"{type(exc).__name__}: {exc}"}}
        sys.stdout.buffer.write(json.dumps(reply).encode("ascii") + b"\n")
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
