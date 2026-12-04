import json
import os
import shutil
import time

from . import console, limits
from .candidate import load_candidate, prepare_run_folder, start_params
from .console import emit, emit_error
from .errors import UsageError
from .gitutil import require_git
from .interview import (
    AiOnlyInteractive, AiOnlyScripted, InteractiveInterviewer, ScriptedInterviewer, Session,
    Stopped, conduct,
)
from .reference import Reference
from .script import load_script
from .systems import ClassSystem
from .validate import validate_ranking, validate_transcript

COMPARED_METHODS = ("start", "suggest", "record", "notes", "report")


class RunResult(object):

    def __init__(self, exit_code, valid, out_dir, files, problems, warnings, limit_violations):
        self.exit_code = exit_code
        self.valid = valid
        self.out_dir = out_dir
        self.files = files
        self.problems = problems
        self.warnings = warnings
        self.limit_violations = limit_violations

    def __repr__(self):
        return "<harness run: exit code %d, %d problem(s), %d warning(s), files in %s>" % (
            self.exit_code, len(self.problems), len(self.warnings), self.out_dir,
        )


def _is_kit(folder):
    return os.path.isfile(os.path.join(folder, "harness", "__init__.py")) and os.path.isdir(
        os.path.join(folder, "candidates")
    )


def find_kit_dir():
    places = []
    if os.environ.get("STARTER_KIT_DIR"):
        places.append(os.environ["STARTER_KIT_DIR"])
    places.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    folder = os.getcwd()
    while True:
        places.append(folder)
        parent = os.path.dirname(folder)
        if parent == folder:
            break
        folder = parent
    for place in places:
        if _is_kit(place):
            return os.path.abspath(place)
    return None


def resolve_candidate(candidate):
    value = candidate or os.environ.get("HARNESS_CANDIDATE")
    if value:
        return os.path.abspath(str(value))
    kit = find_kit_dir()
    if kit is None:
        raise UsageError(
            "No candidate folder was given and the starter kit folder was not found. Set the "
            "environment variable STARTER_KIT_DIR to the kit folder, or set HARNESS_CANDIDATE "
            "(or pass a candidate folder) to choose a candidate."
        )
    return os.path.join(kit, "candidates", "candidate_01")


def _timestamp():
    return time.strftime("%Y%m%d-%H%M%S", time.gmtime())


def resolve_out(out_dir, candidate_id):
    value = out_dir or os.environ.get("HARNESS_OUT")
    if value:
        path = os.path.abspath(str(value))
        if os.path.exists(path) and (not os.path.isdir(path) or os.listdir(path)):
            raise UsageError(
                "The output folder %s already exists and is not empty. Choose a new folder, or "
                "delete this one first. The harness never overwrites an earlier run." % path
            )
        return path
    base = os.path.abspath(os.path.join("runs", "%s-%s" % (candidate_id, _timestamp())))
    path = base
    number = 2
    while os.path.exists(path):
        path = "%s-%d" % (base, number)
        number += 1
    return path


def write_json(path, value):
    text = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    try:
        data = text.encode("utf-8")
    except UnicodeEncodeError:
        data = (json.dumps(value, ensure_ascii=True, indent=2) + "\n").encode("ascii")
    with open(path, "wb") as handle:
        handle.write(data)


def _read_json(path, what):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except OSError as exc:
        raise UsageError("%s cannot be read: %s" % (what, exc))
    except (ValueError, RecursionError) as exc:
        raise UsageError("%s is not valid JSON: %s" % (what, exc))


def _latency(calls, violations):
    start_seconds = None
    methods = {}
    for call in calls:
        if call["method"] == "start" and start_seconds is None:
            start_seconds = call["seconds"]
        methods.setdefault(call["method"], []).append(call["seconds"])
    return {
        "start_seconds": start_seconds,
        "methods": dict(
            (
                method,
                {
                    "count": len(times),
                    "mean_seconds": round(sum(times) / len(times), 6),
                    "max_seconds": max(times),
                },
            )
            for method, times in methods.items()
        ),
        "limits": {
            "start_seconds": limits.START_LIMIT_SECONDS,
            "other_seconds": limits.CALL_LIMIT_SECONDS,
        },
        "violations": violations,
    }


def _exit_code(failed, problems):
    if failed:
        return 2
    return 1 if problems else 0


def _write_outputs(run_dir, candidate_id, mode, session, interview_mode):
    transcript = {
        "candidate": candidate_id,
        "mode": mode,
        "interview_mode": interview_mode,
        "lenient": bool(session.lenient),
        "failure": session.failure,
        "calls": session.calls,
        "run_warnings": session.run_warnings,
    }
    problems, warnings = validate_transcript(transcript, Reference(run_dir))
    code = _exit_code(session.failure is not None or bool(session.violations), problems)
    outputs = {
        "transcript.json": transcript,
        "latency.json": _latency(session.calls, session.violations),
        "validation.json": {
            "valid": not problems,
            "exit_code": code,
            "problems": problems,
            "warnings": warnings,
        },
    }
    for method, name in (("start", "brief.json"), ("notes", "notes.json"), ("report", "report.json")):
        for call in session.calls:
            if call["method"] == method and call["error"] is None:
                outputs[name] = call["result"]
    files = {}
    for name, value in outputs.items():
        files[name] = os.path.join(run_dir, name)
        write_json(files[name], value)
    if os.path.isfile(os.path.join(run_dir, "stderr.log")):
        files["stderr.log"] = os.path.join(run_dir, "stderr.log")
    return RunResult(
        code, not problems, run_dir, files, problems, warnings, list(session.violations)
    )


def resolve_interview_mode(interview_mode):
    value = interview_mode or os.environ.get("HARNESS_MODE") or "copilot"
    if value not in limits.INTERVIEW_MODES:
        raise UsageError(
            'The interview mode must be "copilot" or "ai_only", but it is "%s". Give it with '
            "--mode, with mode=..., or in the environment variable HARNESS_MODE." % value
        )
    return value


def resolve_job_description(job_description):
    value = job_description or os.environ.get("HARNESS_JOB_DESCRIPTION")
    if not value:
        return None
    path = os.path.abspath(str(value))
    if not os.path.isfile(path):
        raise UsageError("The job description file %s does not exist." % path)
    return path


def run_interview(make_system, mode, candidate=None, script=None, out_dir=None, lenient=False,
                  interview_mode=None, job_description=None):
    require_git()
    interview_mode = resolve_interview_mode(interview_mode)
    job_file = resolve_job_description(job_description)
    chosen = load_candidate(resolve_candidate(candidate))
    script_path = script or os.environ.get("HARNESS_SCRIPT")
    script_data = load_script(str(script_path)) if script_path else None
    if interview_mode == "ai_only" and script_data is not None:
        for index, turn in enumerate(script_data["turns"]):
            if turn["question"] is not None:
                raise UsageError(
                    'The interview script %s cannot be used in AI-only mode: turns[%d] has its own '
                    '"question". In AI-only mode every question comes from the system, so every '
                    '"question" must be null.' % (script_path, index)
                )
    run_dir = resolve_out(out_dir, chosen.id)
    existed = os.path.isdir(run_dir)
    try:
        os.makedirs(run_dir, exist_ok=True)
    except OSError as exc:
        raise UsageError("The output folder %s cannot be created: %s" % (run_dir, exc))
    try:
        try:
            data_dir, _reference = prepare_run_folder(chosen, run_dir, job_file)
            system, data_root = make_system(data_dir, run_dir)
        except OSError as exc:
            raise UsageError("The output folder %s cannot be written: %s" % (run_dir, exc))
    except UsageError:
        for name in os.listdir(run_dir) if existed else ():
            path = os.path.join(run_dir, name)
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path, ignore_errors=True)
            else:
                try:
                    os.remove(path)
                except OSError:
                    pass
        if not existed:
            shutil.rmtree(run_dir, ignore_errors=True)
        raise

    session = Session(system, lenient)
    if interview_mode == "ai_only":
        interviewer = AiOnlyInteractive() if script_data is None else AiOnlyScripted(script_data)
    elif script_data is None:
        interviewer = InteractiveInterviewer()
    else:
        interviewer = ScriptedInterviewer(script_data)
    interrupted = False
    try:
        try:
            conduct(session, interviewer, start_params(chosen, data_root, interview_mode))
        except Stopped:
            pass
        else:
            exit_warnings, protocol_error = system.finish()
            for message in exit_warnings:
                session.warn("exit", message)
            if protocol_error is not None:
                session.failure = {"kind": "protocol", "method": None, "message": protocol_error}
    except KeyboardInterrupt:
        interrupted = True
        session.interrupted()
    finally:
        system.stop()

    if interviewer.input_lost:
        emit("")
        emit(
            "Input was not available, so the interview was ended at that point. To run without "
            "typing, give an interview script: set HARNESS_SCRIPT, or use --script or script=..."
        )
    result = _write_outputs(run_dir, chosen.id, mode, session, interview_mode)
    console.show_validation(
        result.exit_code, session.failure, result.limit_violations,
        result.problems, result.warnings, result.out_dir,
    )
    if interrupted:
        emit(
            "The run was interrupted. The run folder records it as a failed run (exit code 2). "
            "A harness that was started from the command line itself ends with exit code 130."
        )
        raise KeyboardInterrupt()
    return result


def _need_object(copilot, name):
    if isinstance(copilot, type):
        raise UsageError(
            "%s() needs a copilot object, not a class. Write %s(%s()) with the brackets."
            % (name, name, copilot.__name__)
        )


def run(copilot, candidate=None, script=None, out_dir=None, lenient=False, mode=None,
        job_description=None):
    try:
        _need_object(copilot, "run")
        rank_runs = os.environ.get("HARNESS_RANK_RUNS")
        if rank_runs:
            return rank_candidates(
                lambda data_dir, run_dir: (ClassSystem(copilot=copilot), data_dir),
                "class", [part for part in rank_runs.split(os.pathsep) if part],
                out_dir=out_dir, lenient=lenient,
            )
        return run_interview(
            lambda data_dir, run_dir: (ClassSystem(copilot=copilot), data_dir),
            "class", candidate=candidate, script=script, out_dir=out_dir, lenient=lenient,
            interview_mode=mode, job_description=job_description,
        )
    except UsageError as exc:
        emit_error("harness: %s" % exc)
        return RunResult(3, False, None, {}, [], [], [])


def check(run_dir):
    if not os.path.isdir(run_dir):
        raise UsageError("The run folder %s does not exist." % run_dir)
    transcript = _read_json(os.path.join(run_dir, "transcript.json"), "transcript.json of the run")
    latency = _read_json(os.path.join(run_dir, "latency.json"), "latency.json of the run")
    calls = transcript.get("calls") if isinstance(transcript, dict) else None
    well_formed = isinstance(calls, list) and all(
        isinstance(call, dict) and isinstance(call.get("method"), str) for call in calls
    )
    if not well_formed or not isinstance(latency, dict):
        raise UsageError(
            "transcript.json or latency.json in %s does not have the format the harness writes."
            % run_dir
        )
    problems, warnings = validate_transcript(transcript, Reference(run_dir))
    violations = latency.get("violations") or []
    code = _exit_code(transcript.get("failure") is not None or bool(violations), problems)
    try:
        write_json(
            os.path.join(run_dir, "validation.json"),
            {"valid": not problems, "exit_code": code, "problems": problems, "warnings": warnings},
        )
    except OSError as exc:
        raise UsageError(
            "validation.json in the run folder %s cannot be written: %s. check writes this file "
            "again, so the folder must be writable." % (run_dir, exc)
        )
    console.show_validation(
        code, transcript.get("failure"),
        [item for item in violations if isinstance(item, dict)] if isinstance(violations, list) else [],
        problems, warnings, os.path.abspath(run_dir),
    )
    return code


def _compared(run_dir):
    transcript = _read_json(os.path.join(run_dir, "transcript.json"), "transcript.json")
    counts = {}
    replies = []
    for call in transcript["calls"]:
        method = call["method"]
        counts[method] = counts.get(method, 0) + 1
        if method in COMPARED_METHODS:
            replies.append((
                "%s#%d" % (method, counts[method]),
                json.dumps([call["result"], call["error"] is None], sort_keys=True),
            ))
    return replies


def compare_runs(first_dir, second_dir):
    first = _compared(first_dir)
    second = _compared(second_dir)
    differences = []
    for (first_label, first_reply), (second_label, second_reply) in zip(first, second):
        if first_label != second_label:
            differences.append({
                "where": first_label,
                "message": "run 1 made the call %s here, run 2 made the call %s."
                % (first_label, second_label),
            })
            break
        if first_reply != second_reply:
            differences.append({
                "where": first_label,
                "message": "The reply of run 1 is not the same as the reply of run 2.",
            })
    if len(first) != len(second):
        differences.append({
            "where": "calls",
            "message": "run 1 has %d compared replies, run 2 has %d." % (len(first), len(second)),
        })
    return differences


def repro(make_system, mode, candidate=None, script=None, out_dir=None, lenient=False,
          interview_mode=None, job_description=None):
    script_path = script or os.environ.get("HARNESS_SCRIPT")
    if not script_path:
        raise UsageError(
            "repro needs an interview script. Give one with --script, or set the environment "
            "variable HARNESS_SCRIPT."
        )
    require_git()
    chosen = load_candidate(resolve_candidate(candidate))
    base = resolve_out(out_dir, chosen.id)
    codes = []
    for name in ("run1", "run2"):
        emit("")
        emit("##### repro: %s #####" % name)
        result = run_interview(
            make_system, mode, candidate=chosen.folder, script=script_path,
            out_dir=os.path.join(base, name), lenient=lenient,
            interview_mode=interview_mode, job_description=job_description,
        )
        codes.append(result.exit_code)
    differences = compare_runs(os.path.join(base, "run1"), os.path.join(base, "run2"))
    code = max(codes + [1 if differences else 0])
    write_json(
        os.path.join(base, "repro.json"),
        {"identical": not differences, "exit_code": code, "differences": differences},
    )
    emit("")
    emit("=== Repro result ===")
    if differences:
        emit("The two runs differ:")
        for difference in differences:
            emit("  - %s: %s" % (difference["where"], difference["message"]))
    else:
        emit("The brief, suggestions, feedback, notes and report of the two runs are identical.")
    emit("Exit codes of the runs: %d and %d. Exit code of repro: %d" % (codes[0], codes[1], code))
    emit("Files saved in: %s" % base)
    return code


def _load_ranked_runs(runs):
    if len(runs) < 2:
        raise UsageError("rank needs the run folders of at least two interviews.")
    reports = []
    job_text = None
    job_file = None
    seen = {}
    for run_dir in runs:
        run_dir = os.path.abspath(str(run_dir))
        if not os.path.isdir(run_dir):
            raise UsageError("The run folder %s does not exist." % run_dir)
        transcript = _read_json(os.path.join(run_dir, "transcript.json"), "transcript.json in %s" % run_dir)
        candidate_id = transcript.get("candidate") if isinstance(transcript, dict) else None
        if not isinstance(candidate_id, str) or not candidate_id:
            raise UsageError("transcript.json in %s does not name a candidate." % run_dir)
        if candidate_id in seen:
            raise UsageError(
                "The run folders %s and %s are both interviews of %s. Give one run per candidate."
                % (seen[candidate_id], run_dir, candidate_id)
            )
        seen[candidate_id] = run_dir
        report_path = os.path.join(run_dir, "report.json")
        if not os.path.isfile(report_path):
            raise UsageError(
                "The run folder %s has no report.json. Only interviews that ended with a report "
                "can be ranked." % run_dir
            )
        report = _read_json(report_path, "report.json in %s" % run_dir)
        path = os.path.join(run_dir, "data", "job_description.md")
        try:
            with open(path, "rb") as handle:
                text = handle.read()
        except OSError as exc:
            raise UsageError("The job description of the run %s cannot be read: %s" % (run_dir, exc))
        if job_text is None:
            job_text, job_file = text, path
        elif text != job_text:
            raise UsageError(
                "The runs %s and %s were made with different job descriptions. Candidates can only "
                "be ranked for the same job description. Interview each candidate with the same "
                "file, using --job-description." % (runs[0], run_dir)
            )
        reports.append({"candidate": candidate_id, "report": report})
    return reports, job_file


def rank_candidates(make_system, mode, runs, out_dir=None, lenient=False):
    reports, job_file = _load_ranked_runs(list(runs))
    rank_dir = resolve_out(out_dir, "ranking")
    try:
        data_dir = os.path.join(rank_dir, "data")
        os.makedirs(data_dir)
        shutil.copyfile(job_file, os.path.join(data_dir, "job_description.md"))
        os.chmod(data_dir, 0o755)
        os.chmod(os.path.join(data_dir, "job_description.md"), 0o644)
        system, data_root = make_system(data_dir, rank_dir)
    except OSError as exc:
        raise UsageError("The output folder %s cannot be written: %s" % (rank_dir, exc))
    session = Session(system, lenient)
    params = {
        "job_description": {"path": data_root.rstrip("/") + "/job_description.md"},
        "reports": reports,
    }
    interrupted = False
    ranking = None
    try:
        try:
            ranking = session.call("rank", params)
        except Stopped:
            pass
        else:
            exit_warnings, protocol_error = system.finish("rank")
            for message in exit_warnings:
                session.warn("exit", message)
            if protocol_error is not None:
                session.failure = {"kind": "protocol", "method": None, "message": protocol_error}
    except KeyboardInterrupt:
        interrupted = True
        session.interrupted()
    finally:
        system.stop()
    problems = []
    replied = bool(session.calls) and session.calls[0]["error"] is None
    if replied:
        problems = validate_ranking(ranking, [item["candidate"] for item in reports])
    warnings = list(session.run_warnings)
    code = _exit_code(session.failure is not None or bool(session.violations), problems)
    outputs = {
        "transcript.json": {
            "mode": mode,
            "lenient": bool(session.lenient),
            "failure": session.failure,
            "calls": session.calls,
            "run_warnings": session.run_warnings,
        },
        "validation.json": {
            "valid": not problems, "exit_code": code, "problems": problems, "warnings": warnings,
        },
    }
    if ranking is not None:
        outputs["ranking.json"] = ranking
    files = {}
    for name, value in outputs.items():
        files[name] = os.path.join(rank_dir, name)
        write_json(files[name], value)
    if os.path.isfile(os.path.join(rank_dir, "stderr.log")):
        files["stderr.log"] = os.path.join(rank_dir, "stderr.log")
    if replied:
        console.show_ranking(ranking)
    console.show_validation(
        code, session.failure, list(session.violations), problems, warnings, rank_dir,
    )
    if interrupted:
        raise KeyboardInterrupt()
    return RunResult(code, not problems, rank_dir, files, problems, warnings, list(session.violations))


def rank(copilot, runs, out_dir=None, lenient=False):
    try:
        _need_object(copilot, "rank")
        return rank_candidates(
            lambda data_dir, run_dir: (ClassSystem(copilot=copilot), data_dir),
            "class", runs, out_dir=out_dir, lenient=lenient,
        )
    except UsageError as exc:
        emit_error("harness: %s" % exc)
        return RunResult(3, False, None, {}, [], [], [])
