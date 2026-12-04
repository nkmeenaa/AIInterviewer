import json
import sys

_lost = None


def emit(text=""):
    global _lost
    if sys.stdout is None or sys.stdout is _lost:
        return
    try:
        try:
            print(text, flush=True)
        except UnicodeEncodeError:
            print(text.encode("ascii", "backslashreplace").decode("ascii"), flush=True)
    except (OSError, ValueError):
        _lost = sys.stdout


def emit_error(text):
    try:
        try:
            print(text, file=sys.stderr, flush=True)
        except UnicodeEncodeError:
            print(text.encode("ascii", "backslashreplace").decode("ascii"), file=sys.stderr, flush=True)
    except (AttributeError, OSError, ValueError):
        pass


def _show(value):
    if isinstance(value, str):
        return value
    if value is None:
        return "(none)"
    return json.dumps(value, ensure_ascii=False)


def _field(obj, key):
    return _show(obj.get(key)) if isinstance(obj, dict) else "(none)"


def _seconds(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return "%.1f" % value
        except (OverflowError, ValueError):
            pass
    return _show(value)


def _items(obj, key):
    value = obj.get(key) if isinstance(obj, dict) else None
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _evidence_count(obj):
    value = obj.get("evidence") if isinstance(obj, dict) else None
    count = len(value) if isinstance(value, list) else 0
    return "%d evidence item%s" % (count, "" if count == 1 else "s")


def _raw(title, value):
    emit("%s (could not be shown as text, raw reply follows)" % title)
    emit(json.dumps(value, ensure_ascii=False, indent=2))


def show_brief(brief):
    emit("")
    emit("=== Interviewer brief ===")
    if not isinstance(brief, dict):
        return _raw("Brief", brief)
    emit(_field(brief, "summary"))
    for number, project in enumerate(_items(brief, "projects"), 1):
        emit("")
        emit(
            "Project %d: %s (repo: %s, build: %s)"
            % (number, _field(project, "name"), _field(project, "repo"), _field(project, "build_status"))
        )
        emit("  Overview: " + _field(project, "overview"))
        emit("  Relevance: " + _field(project, "relevance"))
        for claim in _items(project, "claims"):
            emit(
                "  Claim [%s]: %s (%s)"
                % (_field(claim, "status"), _field(claim, "claim"), _evidence_count(claim))
            )
        for statement in _items(project, "statements"):
            emit("  Statement: %s (%s)" % (_field(statement, "text"), _evidence_count(statement)))
    plan = _items(brief, "plan")
    if plan:
        emit("")
        emit("Plan:")
        for number, step in enumerate(plan, 1):
            emit("  %d. [%s] %s" % (number, _field(step, "area"), _field(step, "focus")))


def show_suggestion(turn, most, suggestion, question):
    emit("")
    emit("--- Question %d of at most %d ---" % (turn, most))
    if question is not None:
        emit("Suggested question: " + question)
    elif isinstance(suggestion, dict) and "question" in suggestion and suggestion["question"] is None:
        emit("The system has nothing more to suggest.")
    else:
        emit("The system has no usable suggestion. The harness result will list the problem.")
    if isinstance(suggestion, dict) and "reason" in suggestion:
        emit("Reason: " + _field(suggestion, "reason"))


def show_feedback(feedback):
    if not isinstance(feedback, dict):
        return _raw("Feedback", feedback)
    emit("Feedback: " + _field(feedback, "assessment"))
    emit("Follow-up: " + _field(feedback, "follow_up"))


def show_notes(notes):
    emit("")
    emit("=== Notes ===")
    if not isinstance(notes, dict):
        return _raw("Notes", notes)
    for group in ("verified", "contradicted", "unclear"):
        entries = _items(notes, group)
        emit("%s (%d):" % (group.capitalize(), len(entries)))
        for note in entries:
            emit("  - %s (%s)" % (_field(note, "text"), _evidence_count(note)))


def show_report(report):
    emit("")
    emit("=== Final report ===")
    if not isinstance(report, dict):
        return _raw("Report", report)
    emit("Verdict: %s (%s)" % (_field(report, "verdict"), _evidence_count(report)))
    emit("Summary: " + _field(report, "summary"))
    for project in _items(report, "projects"):
        emit(
            "Project %s (repo: %s): %s (%s)"
            % (
                _field(project, "name"), _field(project, "repo"),
                _field(project, "verdict"), _evidence_count(project),
            )
        )
    skills = report.get("skills")
    if isinstance(skills, dict):
        for area in ("ownership", "understanding", "design_reasoning"):
            skill = skills.get(area)
            emit("Skill %s: level %s (%s)" % (area, _field(skill, "level"), _evidence_count(skill)))
    for entry in _items(report, "job_fit"):
        emit(
            "Job fit, %s: level %s (%s)"
            % (_field(entry, "requirement"), _field(entry, "level"), _evidence_count(entry))
        )
    for heuristic in _items(report, "heuristics"):
        emit(
            "Heuristic %s: value %s, threshold %s, verdict %s, source %s"
            % (
                _field(heuristic, "name"), _field(heuristic, "raw_value"),
                _field(heuristic, "threshold"), _field(heuristic, "verdict"),
                _field(heuristic, "source"),
            )
        )


def show_validation(exit_code, failure, violations, problems, warnings, out_dir):
    emit("")
    emit("=== Harness result ===")
    if failure is not None:
        emit("The run failed (%s): %s" % (_field(failure, "kind"), _field(failure, "message")))
    for violation in violations:
        emit(
            "Missed limit: %s (call %s) took %s seconds, the limit is %s seconds."
            % (
                _field(violation, "method"), _field(violation, "call"),
                _seconds(violation.get("seconds")), _field(violation, "limit_seconds"),
            )
        )
    if problems:
        emit("%d problem%s found in the replies:" % (len(problems), "" if len(problems) == 1 else "s"))
        for problem in problems[:20]:
            emit("  - [%s] %s: %s" % (problem["kind"], problem["where"], problem["message"]))
        if len(problems) > 20:
            emit("  ... and %d more, see validation.json." % (len(problems) - 20))
    else:
        emit("No problems found in the replies.")
    if warnings:
        emit("%d warning%s:" % (len(warnings), "" if len(warnings) == 1 else "s"))
        for warning in warnings[:20]:
            emit("  - %s: %s" % (warning["where"], warning["message"]))
        if len(warnings) > 20:
            emit("  ... and %d more, see validation.json." % (len(warnings) - 20))
    emit(
        "The harness checks formats, evidence and time limits only. It does not score a system: "
        "a run without problems means the format is right, nothing more."
    )
    emit("Exit code: %d" % exit_code)
    if out_dir is not None:
        emit("Files saved in: %s" % out_dir)


def show_ranking(ranking):
    emit("")
    emit("=== Ranking ===")
    if not isinstance(ranking, dict):
        return _raw("Ranking", ranking)
    for number, entry in enumerate(_items(ranking, "ranking"), 1):
        emit("%d. %s: %s" % (number, _field(entry, "candidate"), _field(entry, "reason")))
