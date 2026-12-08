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
        
        self.pending_follow_up = None
        self.main_question_count = 0 
        self.last_area = "ownership"
        self.last_project = None

        model_path = os.path.join("models", "mistral-7b-instruct-v0.2.Q4_K_M.gguf")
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
                    "evidence": [commit_ev], #HEre now only Number of commits and latest commit hash is being added as evidence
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

#...........................................
# For each project, we generate a relevance statement using the LLM to explain how the project relates to the job requirements. If no requirements are provided, we default to a general statement. We also summarize the claims made in the resume for that project.
            job_req_text = " ".join(self.requirements) if self.requirements else "General software engineering role."
            claims_text = " ".join(claims) if claims else "Code repository."
            
            rel_prompt = (
                f"[INST] Write exactly one short, plain-text sentence explaining how the project '{name}' "
                f"is relevant to these job requirements: {job_req_text}\n"
                f"Project details: {claims_text}\n\n"
                f"Output ONLY the sentence. No quotes, no markdown, no line breaks. [/INST]"
            )
            rel_output = self.llm(rel_prompt, max_tokens=40, temperature=0.0, echo=False)
            relevance_text = clean_single_line(rel_output["choices"][0]["text"])
            if not relevance_text:
                relevance_text = "Evaluated against job requirements during technical interview."

# Dynamically evaluate claims made in the resume against the repository metadata using the LLM. Each claim is classified as 'verified', 'contradicted', or 'unverifiable' based on the evidence available.
                        # --- Extract real codebase context for the LLM ---
            readme_text = "No README found."
            for p in paths:
                if "readme" in p.lower():
                    try:
                        raw_readme = git(repo_path, "cat-file", "blob", "main:" + p)
                        readme_text = raw_readme.decode("utf-8", "ignore")[:1500] 
                        break
                    except Exception:
                        pass
            
            logic_summary = "No parsed logic."
            if extracted_logic:
                logic_summary = ", ".join(list(extracted_logic.keys())[:10])
           
            claim_objects = []
            for line in claims:
                claim_text = bullet_text(line)
                if not claim_text:
                    continue

                claim_prompt = (
                    f"[INST] Evaluate this resume claim based on the actual repository contents.\n"
                    f"Claim: {claim_text}\n\n"
                    f"Repository README (Excerpt):\n{readme_text}\n\n"
                    f"Parsed Code Files/Modules: {logic_summary}\n\n"
                    f"Does this repository context clearly prove this claim is 'verified', prove it is 'contradicted', "
                    f"or is it still 'unverifiable' (e.g., missing specific proof)?\n"
                    f"Output ONLY one word: verified, contradicted, or unverifiable. [/INST]"
                )
                
                claim_output = self.llm(claim_prompt, max_tokens=10, temperature=0.0, echo=False)
                raw_status = clean_single_line(claim_output["choices"][0]["text"]).lower()
                
                if "verified" in raw_status and "unverifiable" not in raw_status:
                    claim_status = "verified"
                elif "contradicted" in raw_status:
                    claim_status = "contradicted"
                else:
                    claim_status = "unverifiable"
                    
                claim_evidence = [{"type": "resume", "quote": line}]
                if claim_status != "unverifiable":
                    claim_evidence.extend(repo_evidence)
                    
                claim_objects.append({
                    "claim": claim_text,
                    "status": claim_status,
                    "evidence": claim_evidence
                })
            


#............................................


            brief_projects.append(
                {
                    "name": name,
                    "repo": repo["name"],
                    "overview": f"Repository {repo['name']} with {len(paths)} file(s) and {commits} commit(s).",
                    "relevance": relevance_text,
                    "build_status": build["status"] if build is not None else "unknown",
                    "claims": claim_objects,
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
        
        # If we have a follow-up from the last turn, ask it immediately and don't advance the rotation!
        if self.pending_follow_up:
            generated_question = self.pending_follow_up
            self.pending_follow_up = None  
            reason_text = f"Follow-up question to probe deeper into {self.last_area}."
            area = self.last_area
            project = self.last_project
        else:
            # Generate a brand new question and advance the rotation
            self.main_question_count += 1
            area = areas[(self.main_question_count - 1) % len(areas)]
            project = (
                self.projects[(self.main_question_count - 1) % len(self.projects)]
                if self.projects
                else None
            )
            
            # Save these so any follow-ups stay on the right topic
            self.last_area = area
            self.last_project = project

            proj_context = project["summary"] if project else self.context_summary
            
            # Feed past questions to the LLM so it doesn't repeat itself
            asked_qs = "\n".join([f"- {t['question']}" for t in self.interview_transcript])
            history_prompt = f"Questions already asked (DO NOT REPEAT):\n{asked_qs}\n" if asked_qs else ""

            prompt = (
                f"[INST] You are a senior software engineer conducting a rigorous technical interview.\n"
                f"Candidate's Project Context: {proj_context}\n"
                f"{history_prompt}"
                f"Your goal is to verify if they actually wrote this code. Probe the '{area}' area.\n"
                f"Ask ONE highly specific, challenging technical question about their code architecture, specific files, or trade-offs. "
                f"Do not be polite. Output strictly the question text and nothing else. [/INST]"
            )

            output = self.llm(prompt, max_tokens=80, temperature=0.0, echo=False)
            generated_question = clean_single_line(output["choices"][0]["text"])
            if not generated_question:
                generated_question = "Can you walk through the core architecture and key trade-offs in your implementation?"
            reason_text = f"Probing {area} based on repository AST and Git analysis."

        reply = {
            "question": generated_question,
            "reason": reason_text,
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
            f"Answer: {candidate_answer}\n\n"
            f"Return ONLY a valid JSON object matching exactly this schema:\n"
            f"{{\n"
            f"  \"assessment\": \"One sentence evaluating the technical depth of the answer.\",\n"
            f"  \"follow_up\": \"A specific follow-up question, or null if no follow-up is needed.\"\n"
            f"}}\n"
            f"Rules:\n"
            f"- If the answer is evasive, blank, or admits copying, 'follow_up' MUST be a question.\n"
            f"- Do NOT write the follow-up question inside the assessment string.\n"
            f"[/INST]"
        )

        output = self.llm(prompt, max_tokens=150, temperature=0.0, echo=False)
        response_text = output["choices"][0]["text"].strip()

        try:
            clean_text = response_text.replace("```json", "").replace("```", "").strip()
            # Strip out conversational filler before and after the JSON
            start = clean_text.find('{')
            end = clean_text.rfind('}') + 1
            if start != -1 and end != 0:
                clean_text = clean_text[start:end]
                
            eval_data = json.loads(clean_text)
            
            raw_assessment = str(eval_data.get("assessment") or "Answer recorded.")
            raw_fu = eval_data.get("follow_up")
            
            # DEFENSIVE FALLBACK: If Mistral glues the follow-up inside the assessment, rescue it!
            if "Follow-up:" in raw_assessment:
                parts = raw_assessment.split("Follow-up:")
                raw_assessment = parts[0].strip()
                if not raw_fu or str(raw_fu).strip().lower() in ["null", "none", ""]:
                    raw_fu = parts[1].strip()

            assessment = clean_single_line(raw_assessment)
            
            if raw_fu and str(raw_fu).strip().lower() not in ["null", "none", "", "false"]:
                follow_up = clean_single_line(str(raw_fu))
            else:
                follow_up = None
                
        except Exception:
            assessment = "Candidate answer recorded for technical review."
            follow_up = None

        # Save the follow-up so suggest() can use it on the next turn
        self.pending_follow_up = follow_up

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
            f"[INST] Evaluate this candidate's technical interview.\n"
            f"Context: {self.context_summary}\n"
            f"Transcript:\n{transcript_text}\n\n"
            f"Provide a JSON response matching exactly this schema:\n"
            f"{{\"verdict\": \"Author\" or \"Not Author\" or \"Inconclusive\", \"ownership\": integer 1-4 or null, \"understanding\": integer 1-4 or null, \"design_reasoning\": integer 1-4 or null}}\n\n"
            f"CRITICAL RULES FOR VERDICT:\n"
            f"- If the candidate provides specific architectural details or correctly identifies false premises in your questions, you MUST output \"Author\".\n"
            f"- If the candidate is evasive, admits they copied it, or says they don't know, you MUST output \"Not Author\".\n"
            f"- Only use \"Inconclusive\" if the transcript is entirely blank.\n\n"
            f"Skill scale: 1 (knows what it does), 2 (knows how it works), 3 (knows why trade-offs were made), 4 (can adapt to new constraints).\n"
            f"Only return the raw JSON object. [/INST]"
        )

        output = self.llm(prompt, max_tokens=150, temperature=0.0, echo=False)
        response_text = output["choices"][0]["text"].strip()
        
        final_verdict = "Inconclusive"
        scores = {"ownership": None, "understanding": None, "design_reasoning": None}
        
        try:
            clean_text = response_text.replace("```json", "").replace("```", "").strip()
            start_idx = clean_text.find('{')
            end_idx = clean_text.rfind('}') + 1
            if start_idx != -1 and end_idx != 0:
                eval_data = json.loads(clean_text[start_idx:end_idx])
                
                raw_verdict = str(eval_data.get("verdict", "")).title()
                if raw_verdict in ["Author", "Not Author", "Inconclusive"]:
                    final_verdict = raw_verdict
                    
                for skill in scores.keys():
                    val = eval_data.get(skill)
                    if isinstance(val, int) and 1 <= val <= 4:
                        scores[skill] = val
        except (json.JSONDecodeError, TypeError):
            pass 

        all_evidence = list(self.collected_evidence)
        for p in self.projects:
            all_evidence.extend(p["evidence"])

        if final_verdict != "Inconclusive" and not all_evidence:
            final_verdict = "Inconclusive"
            scores = {"ownership": None, "understanding": None, "design_reasoning": None}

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

        return {
            "verdict": final_verdict,
            "evidence": all_evidence,
            "summary": f"Completed {self.turn_count}-turn evaluation; overall verdict is {final_verdict}. Skills scored via LLM.",
            "projects": project_reports,
            "skills": {
                "ownership": {"level": scores["ownership"], "evidence": all_evidence if scores["ownership"] else []},
                "understanding": {"level": scores["understanding"], "evidence": all_evidence if scores["understanding"] else []},
                "design_reasoning": {"level": scores["design_reasoning"], "evidence": all_evidence if scores["design_reasoning"] else []},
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
        # 1. Read and parse the shared job description
        job_lines = read_text(job_description["path"]).split("\n")
        requirements = requirement_lines(job_lines)
        job_req_text = "\n".join(requirements) if requirements else "No specific requirements found."

        scored_reports = []
        for entry in reports:
            rep_data = entry.get("report", {})
            verdict = rep_data.get("verdict", "Inconclusive")
            
            # Primary sort key: Author = 0, Inconclusive = 1, Not Author = 2
            verdict_score = 0 if verdict == "Author" else (1 if verdict == "Inconclusive" else 2)
            
            # Secondary sort key: Sum of skill levels
            skills = rep_data.get("skills", {})
            total_skill_points = 0
            for skill_data in skills.values():
                lvl = skill_data.get("level")
                if isinstance(lvl, int):
                    total_skill_points += lvl

            # Dynamic LLM Job Fit Evaluation based on the Job Description
            prompt = (
                f"[INST] Evaluate how well this candidate fits the job requirements based on their interview summary.\n"
                f"Job Requirements:\n{job_req_text}\n\n"
                f"Candidate Summary:\n{rep_data.get('summary', '')}\n"
                f"Verdict: {verdict}\n\n"
                f"Return ONLY a valid JSON object matching exactly this schema:\n"
                f"{{\"job_fit_score\": integer between 1 and 5}}\n"
                f"[/INST]"
            )
            
            output = self.llm(prompt, max_tokens=50, temperature=0.0, echo=False)
            response_text = output["choices"][0]["text"].strip()
            
            job_fit_score = 1
            try:
                clean_text = response_text.replace("```json", "").replace("```", "").strip()
                start = clean_text.find('{')
                end = clean_text.rfind('}') + 1
                if start != -1 and end != 0:
                    eval_data = json.loads(clean_text[start:end])
                    job_fit_score = int(eval_data.get("job_fit_score", 1))
            except Exception:
                pass
                    
            scored_reports.append({
                "candidate": entry.get("candidate", "unknown"),
                "verdict": verdict,
                "verdict_score": verdict_score,
                "skill_points": total_skill_points,
                "job_fit": job_fit_score
            })

        # Sort Order: 
        # 1. Best Verdict (Author first)
        # 2. Highest Job Fit Score (from the LLM reading the job_description.md)
        # 3. Highest Skill Points
        # 4. Alphabetical by candidate ID (Deterministic tie-breaker)
        sorted_reports = sorted(
            scored_reports, 
            key=lambda x: (x["verdict_score"], -x["job_fit"], -x["skill_points"], x["candidate"])
        )
        
        ranking_list = []
        for s_rep in sorted_reports:
            ranking_list.append(
                {
                    "candidate": s_rep["candidate"],
                    "reason": f"Verdict: {s_rep['verdict']} | Job Fit: {s_rep['job_fit']}/5 | Skills: {s_rep['skill_points']} pts.",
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
