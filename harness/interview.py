import json
import time

from . import console, limits
from .console import emit
from .errors import SystemFailure
from .validate import usable_question

HELP_TEXT = (
    "Press Enter to ask the suggested question as given.\n"
    "Type a question and press Enter to ask your own question instead.\n"
    "/notes  show the live notes\n"
    "/end    end the interview and get the report\n"
    "/help   show this help"
)


class Stopped(Exception):
    pass


class Session(object):

    def __init__(self, system, lenient):
        self.system = system
        self.lenient = lenient
        self.calls = []
        self.violations = []
        self.failure = None
        self.run_warnings = []
        self._counts = {}

    def call(self, method, params=None):
        params = {} if params is None else params
        if method == "start":
            limit = limits.START_LIMIT_SECONDS
        elif method == "rank":
            limit = limits.RANK_LIMIT_SECONDS
        else:
            limit = limits.CALL_LIMIT_SECONDS
        number = self._counts.get(method, 0) + 1
        self._counts[method] = number
        entry = {
            "method": method,
            "params": json.loads(json.dumps(params)),
            "result": None,
            "error": None,
            "seconds": 0.0,
        }
        self.calls.append(entry)
        began = time.monotonic()
        try:
            value, seconds, late = self.system.call(method, params, limit, self.lenient)
        except SystemFailure as failure:
            entry["error"] = failure.message
            entry["seconds"] = round(failure.seconds, 6)
            if failure.kind == "limit":
                self._violation(method, number, failure.seconds, limit)
            self.failure = {"kind": failure.kind, "method": method, "message": failure.message}
            raise Stopped()
        except KeyboardInterrupt:
            entry["error"] = "The run was interrupted during this call."
            entry["seconds"] = round(time.monotonic() - began, 6)
            self.interrupted(method)
            raise
        entry["result"] = value
        entry["seconds"] = round(seconds, 6)
        if late:
            self._violation(method, number, seconds, limit)
        return value

    def _violation(self, method, number, seconds, limit):
        self.violations.append({
            "method": method,
            "call": number,
            "seconds": round(seconds, 6),
            "limit_seconds": limit,
        })

    def interrupted(self, method=None):
        if self.failure is None:
            self.failure = {
                "kind": "system",
                "method": method,
                "message": "The run was interrupted (KeyboardInterrupt) before it finished.",
            }

    def warn(self, where, message):
        self.run_warnings.append({"where": where, "message": message})


class ScriptedInterviewer(object):

    def __init__(self, script):
        self._turns = script["turns"]
        self._notes = script["notes_after_each_turn"]
        self.input_lost = False

    def wants_turn(self, turn):
        return turn <= len(self._turns)

    def choose(self, session, turn, suggestion, question):
        own = self._turns[turn - 1]["question"]
        if own is not None:
            emit("Asked instead (from the script): " + own)
            return own
        if question is None:
            session.warn("suggest#%d" % turn, "script ended early at turn %d: no suggestion" % turn)
            emit("The script asks for the suggested question, but there is none. Ending the interview.")
            return None
        return question

    def answer(self, turn):
        answer = self._turns[turn - 1]["answer"]
        emit("Candidate's answer (from the script): " + answer)
        return answer

    def after_turn(self, session):
        if self._notes:
            console.show_notes(session.call("notes"))


class AiOnlyScripted(ScriptedInterviewer):

    def choose(self, session, turn, suggestion, question):
        if question is None:
            emit("AI-only mode: the system suggested no question, so the interview ends here.")
            return None
        emit("AI-only mode: the question is asked as it is.")
        return question


class InteractiveInterviewer(object):

    def __init__(self):
        self.input_lost = False

    def _read(self, prompt):
        try:
            return input(prompt)
        except Exception:
            self.input_lost = True
            return None

    def wants_turn(self, turn):
        return not self.input_lost

    def choose(self, session, turn, suggestion, question):
        while True:
            if question is None:
                line = self._read("Type your own question, /notes, /end, /help > ")
            else:
                line = self._read("Enter = ask it, or type your own question, /notes, /end, /help > ")
            if line is None:
                return None
            line = " ".join(line.replace("\r", " ").replace("\n", " ").split())
            if line == "":
                if question is None:
                    emit("There is no suggestion to ask. Type your own question, or /end.")
                    continue
                return question
            if line == "/end":
                return None
            if line == "/help":
                emit(HELP_TEXT)
            elif line == "/notes":
                console.show_notes(session.call("notes"))
            elif line.startswith("/"):
                emit("Unknown command %s. Type /help for the commands." % line.split(" ")[0])
                continue
            else:
                return line
            console.show_suggestion(turn, limits.MAX_QUESTIONS, suggestion, question)

    def answer(self, turn):
        line = self._read("Candidate's answer > ")
        if line is None:
            return ""
        return line.replace("\r", "")

    def after_turn(self, session):
        pass


class AiOnlyInteractive(InteractiveInterviewer):

    def choose(self, session, turn, suggestion, question):
        if question is None:
            emit("AI-only mode: the system suggested no question, so the interview ends here.")
            return None
        emit("AI-only mode: the question is asked as it is.")
        return question


def conduct(session, interviewer, start_params):
    console.show_brief(session.call("start", start_params))
    turn = 0
    while turn < limits.MAX_QUESTIONS and interviewer.wants_turn(turn + 1):
        suggestion = session.call("suggest")
        question = usable_question(suggestion)
        console.show_suggestion(turn + 1, limits.MAX_QUESTIONS, suggestion, question)
        asked = interviewer.choose(session, turn + 1, suggestion, question)
        if asked is None:
            break
        turn += 1
        session.call("asked", {"question": asked})
        answer = interviewer.answer(turn)
        console.show_feedback(session.call("record", {"candidate_answer": answer}))
        interviewer.after_turn(session)
    report = session.call("report")
    console.show_report(report)
    return report
