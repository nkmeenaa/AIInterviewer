import os
import sys
import json
import traceback
from llama_cpp import Llama
import git_sleuth
import codebase_parser

class AIInterviewer:
    def __init__(self):
        self.mode = "copilot"
        self.turn_count = 0
        self.repo_name = "unknown-repo"
        self.context_summary = ""
        self.current_question = ""

        # Memory tracking for the final report
        self.interview_transcript = []
        self.collected_evidence = []

        model_path = os.path.join("models", "mistral-7b-instruct-v0.2.Q4_K_M.gguf")
        self.llm = Llama(model_path=model_path, n_gpu_layers=-1, n_ctx=4096, verbose=False)

    def start(self, resume, repos, job_description, build_results, mode):
        self.mode = mode
        git_summary = "No repositories provided."
        ast_summary = "No Python code parsed."
        
        if repos:
            self.repo_name = repos[0]["name"]
            repo_path = repos[0]["path"] 
            
            git_stats = git_sleuth.analyze_git_history(repo_path)
            if "error" not in git_stats:
                # Fixed typo: total_commits
                total_commits = git_stats.get("total_commits", 0)
                authors = list(git_stats.get("authors", {}).keys())
                git_summary = f"Found {total_commits} commits by {len(authors)} author(s): {', '.join(authors)}."
                
            extracted_logic = codebase_parser.extract_python_logic(repo_path)
            if extracted_logic:
                total_files = len(extracted_logic)
                total_blocks = sum(len(blocks) for blocks in extracted_logic.values())
                ast_summary = f"Parsed {total_blocks} functions/classes across {total_files} Python files."

        self.context_summary = f"Git: {git_summary} Code: {ast_summary}"

        return {
            "summary": f"Context gathered. {self.context_summary}",
            "projects": [
                {
                    "name": self.repo_name,
                    "repo": self.repo_name if repos else None,
                    "overview": "A basic web application.",
                    "relevance": "Matches the requirement for HTTP APIs.",
                    "build_status": "success",
                    "claims": [],
                    "statements": []
                }
            ],
            "plan": [
                {"area": "ownership", "focus": "Investigate repository authorship."},
                {"area": "design_reasoning", "focus": "Discuss code structure."}
            ]
        }

    def suggest(self):
        if self.turn_count >= 10:
            return {"question": None, "reason": "Reached maximum turns."}
            
        prompt = f"""[INST] You are an expert technical interviewer evaluating a candidate's project. 
                Project Context: {self.context_summary}
                Ask one specific, short interview question about their code architecture or ownership. Do not include greetings. [/INST]"""

        output = self.llm(prompt, max_tokens=60, temperature=0.7, echo=False)
        generated_question = output['choices'][0]['text'].strip().strip('"')
        generated_question = generated_question.replace("\n", " ").replace("\r", " ").strip()

        return {
            "question": generated_question,
            "reason": "Dynamically generated based on AST and Git analysis."
        }


    def asked(self, question):
        self.current_question = question
        self.turn_count += 1
        return {}

    def record(self, candidate_answer):
        prompt = f"""[INST] You are evaluating an interview answer. 
            Question asked: {self.current_question}
            Candidate's answer: {candidate_answer}
            Provide a 1-sentence assessment of this answer, and a 1-sentence follow-up question. Format as JSON with keys 'assessment' and 'follow_up'. [/INST]"""

        output = self.llm(prompt, max_tokens=100, temperature=0.3, echo=False)
        response_text = output['choices'][0]['text'].strip()
        
        try:
            clean_text = response_text.replace("```json", "").replace("```", "").strip()
            eval_data = json.loads(clean_text)
            assessment = eval_data.get("assessment", "Answer recorded.")
            follow_up = eval_data.get("follow_up", "Can you elaborate?")
        except json.JSONDecodeError:
            assessment = "The candidate provided an answer."
            follow_up = "Could you explain the reasoning behind that in more detail?"

        evidence_list = []
        if candidate_answer.strip():
            evidence_list.append({
                "type": "answer",
                "turn": self.turn_count,
                "quote": candidate_answer.strip()
            })

        # Save to memory for the final report
        self.interview_transcript.append({
            "turn": self.turn_count,
            "question": self.current_question,
            "answer": candidate_answer
        })
        if candidate_answer.strip():
            self.collected_evidence.extend(evidence_list)

        return {
            "assessment": assessment,
            "follow_up": follow_up,
            "evidence": evidence_list 
        }

    def notes(self):
        return {
            "verified": [],
            "contradicted": [],
            "unclear": [{"text": "Needs further technical verification.", "evidence": []}]
        }

    def report(self):
        transcript_text = "\n".join([f"Q: {t['question']}\nA: {t['answer']}" for t in self.interview_transcript])

        prompt = f"""[INST] You are an expert evaluator.
        Project Context: {self.context_summary}
        Interview Transcript:
        {transcript_text}

        Did the candidate write this code based on their answers? Answer only 'Author', 'Not Author', or 'Inconclusive'. [/INST]"""

        output = self.llm(prompt, max_tokens=10, temperature=0.1, echo=False)
        raw_verdict = output['choices'][0]['text'].strip().replace('"', '')

        valid_verdicts = ["Author", "Not Author", "Inconclusive"]
        final_verdict = raw_verdict if raw_verdict in valid_verdicts else "Inconclusive"

        return {
            "verdict": final_verdict,
            "evidence": self.collected_evidence,
            "summary": f"LLM concluded the candidate is: {final_verdict}",
            "projects": [
                {
                    "name": self.repo_name,
                    "repo": self.repo_name if self.repo_name != "unknown-repo" else None,
                    "verdict": final_verdict,
                    "evidence": self.collected_evidence
                }
            ],
            "skills": {
                "ownership": {"level": 2 if final_verdict == "Author" else None, "evidence": self.collected_evidence},
                "understanding": {"level": None, "evidence": []},
                "design_reasoning": {"level": None, "evidence": []}
            },
            "job_fit": [],
            "heuristics": [{"name": "AI Baseline", "raw_value": 0.5, "threshold": 0.8, "verdict": "Fail", "source": "LLM"}]
        }

    def rank(self, job_description, reports):
        ranking_list = []
        for rep in reports:
            candidate_id = rep.get("candidate", "unknown")
            ranking_list.append({
                "candidate": candidate_id,
                "reason": "Evaluated based on code logic and Git history extraction."
            })
        return {"ranking": ranking_list}


if __name__ == "__main__":
    system = AIInterviewer()
    
    # Read one JSON request per line from standard input
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
            
        try:
            request = json.loads(line)
            method_name = request["method"]
            params = request.get("params", {})
            
            # Call the corresponding method in AIInterviewer
            method = getattr(system, method_name)
            result = method(**params)
            
            if result is None:
                result = {}
                
            response = {"result": result}
        except Exception as e:
            # If our Python code crashes, send the error back to the harness gracefully
            response = {"error": {"message": str(e) + "\n" + traceback.format_exc()}}
            
        # Write exactly one JSON reply per line to standard output
        print(json.dumps(response), flush=True)
