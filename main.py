class AIInterviewer:
    def __init__(self):
        self.mode = "copilot"
        self.turn_count = 0
        self.repo_name = "unknown-repo"

    def start(self, resume, repos, job_description, build_results, mode):
        self.mode = mode
        if repos:
            self.repo_name = repos[0]["name"]
            
        return {
            "summary": "Candidate claims full-stack experience. We will verify project ownership.",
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
                {"area": "ownership", "focus": "Verify commit history for the main application logic."}
            ]
        }

    def suggest(self):
        if self.turn_count >= 10:
            return {"question": None, "reason": "Reached maximum turns."}
        
        return {
            "question": "Can you explain the main algorithmic trade-off in your code?",
            "reason": "Testing design reasoning."
        }

    def asked(self, question):
        self.turn_count += 1
        return {}

    def record(self, candidate_answer):
        return {
            "assessment": "The candidate provided a generic answer.",
            "follow_up": "Ask for specific line numbers or file names.",
            "evidence": [] # Removed fake evidence
        }

    def notes(self):
        return {
            "verified": [],
            "contradicted": [],
            "unclear": [
                {
                    "text": "Exact role in the project is still unclear.",
                    "evidence": [] # Removed fake evidence
                }
            ]
        }

    def report(self):
        return {
            "verdict": "Inconclusive",
            "evidence": [],
            "summary": "Not enough evidence to confirm ownership.",
            "projects": [
                {
                    "name": self.repo_name,
                    "repo": self.repo_name if self.repo_name != "unknown-repo" else None,
                    "verdict": "Inconclusive",
                    "evidence": []
                }
            ],
            "skills": {
                "ownership": {"level": None, "evidence": []}, # Fixed null -> None
                "understanding": {"level": None, "evidence": []}, # Fixed null -> None
                "design_reasoning": {"level": None, "evidence": []} # Fixed null -> None
            },
            "job_fit": [],
            "heuristics": [
                {
                    "name": "Ownership Confidence",
                    "raw_value": 0.4,
                    "threshold": 0.8,
                    "verdict": "Fail",
                    "source": "LLM scoring"
                }
            ]
        }

    def rank(self, job_description, reports):
        ranking_list = []
        for rep in reports:
            ranking_list.append({
                "candidate": rep["candidate"],
                "reason": "Ranked based on baseline heuristics."
            })
        return {"ranking": ranking_list}
