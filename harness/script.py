import json

from . import limits
from .errors import UsageError
from .validate import has_line_break, is_text


def load_script(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as exc:
        raise UsageError("The interview script %s cannot be read: %s" % (path, exc))
    except (ValueError, RecursionError) as exc:
        raise UsageError("The interview script %s is not valid JSON: %s" % (path, exc))

    def bad(message):
        return UsageError("The interview script %s is not valid: %s" % (path, message))

    if not isinstance(data, dict):
        raise bad('it must be a JSON object with a "turns" list.')
    notes = data.get("notes_after_each_turn", True)
    if not isinstance(notes, bool):
        raise bad('"notes_after_each_turn" must be true or false.')
    turns = data.get("turns")
    if not isinstance(turns, list):
        raise bad('"turns" must be a list (it may be empty).')
    if len(turns) > limits.MAX_QUESTIONS:
        raise bad(
            "it has %d turns, but an interview has at most %d questions."
            % (len(turns), limits.MAX_QUESTIONS)
        )
    checked = []
    for index, turn in enumerate(turns):
        where = "turns[%d]" % index
        if not isinstance(turn, dict):
            raise bad("%s must be an object." % where)
        if "question" not in turn:
            raise bad(
                '%s has no "question". Use null to ask the suggested question as given.' % where
            )
        question = turn["question"]
        if question is not None and not (is_text(question) and not has_line_break(question)):
            raise bad('%s: "question" must be null or text without line breaks.' % where)
        answer = turn.get("answer")
        if not isinstance(answer, str):
            raise bad('%s: "answer" must be a string (it may be empty).' % where)
        checked.append({"question": question, "answer": answer})
    return {"notes_after_each_turn": notes, "turns": checked}
