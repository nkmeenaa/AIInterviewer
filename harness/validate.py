import json
import math
import re

from .reference import is_commit_id, normalize, path_problem

AREAS = ("ownership", "understanding", "design_reasoning", "job_fit")
SKILL_AREAS = ("ownership", "understanding", "design_reasoning")
VERDICTS = ("Author", "Not Author", "Inconclusive")
CLAIM_STATUSES = ("verified", "contradicted", "unverifiable")
BUILD_STATUSES = ("success", "failure", "unknown")
EVIDENCE_TYPES = ("code", "commit", "build", "answer", "resume", "job_description")
REPOSITORY_EVIDENCE = ("code", "commit", "build")
NOTE_GROUPS = ("verified", "contradicted", "unclear")

_NO_REPOSITORY = "it has no repository evidence (an evidence object of type code, commit or build)."
_NO_CONVERSATION = "it has no conversation evidence (an evidence object of type answer)."


def is_text(value):
    return isinstance(value, str) and re.search(r"\S", value) is not None


def is_integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def is_number(value):
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    return isinstance(value, float) and math.isfinite(value)


def has_line_break(value):
    return "\n" in value or "\r" in value


def usable_question(suggestion):
    if not isinstance(suggestion, dict):
        return None
    question = suggestion.get("question")
    if is_text(question) and not has_line_break(question):
        return question
    return None


def describe(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return "the number %r" % (value,)
    if isinstance(value, str):
        if value == "":
            return "an empty string"
        if not is_text(value):
            return "a string with only whitespace"
        return "the string %s" % shown(value, 40)
    if isinstance(value, list):
        return "a list"
    if isinstance(value, dict):
        return "an object"
    return "a value of type %s" % type(value).__name__


def shown(text, most=200):
    return json.dumps(text if len(text) <= most else text[:most - 3] + "...")


def _quoted(values):
    return ", ".join(json.dumps(value) for value in values)


class _Evidence(object):

    def __init__(self, count, types):
        self.count = count
        self.types = types

    def has_repository(self):
        return any(kind in REPOSITORY_EVIDENCE for kind in self.types)

    def has_conversation(self):
        return "answer" in self.types


class _Checker(object):

    def __init__(self, label, reference, answers, problems, warnings):
        self.label = label
        self.reference = reference
        self.answers = answers
        self.problems = problems
        self.warnings = warnings


    def problem(self, path, message, kind="format"):
        self.problems.append({"where": "%s %s" % (self.label, path), "kind": kind, "message": message})

    def warning(self, path, message):
        self.warnings.append({"where": "%s %s" % (self.label, path), "message": message})


    def present(self, obj, key, path):
        if key not in obj:
            self.problem(path, 'The field "%s" is missing.' % key)
            return False
        return True

    def text(self, obj, key, path, nullable=False, one_line=False, optional=False):
        here = "%s.%s" % (path, key)
        if key not in obj:
            if optional:
                return True
            return self.present(obj, key, path)
        value = obj[key]
        if value is None and nullable:
            return True
        if not is_text(value):
            self.problem(
                here,
                '"%s" must be text%s (a string with at least one visible character), but it is %s.'
                % (key, " or null" if nullable else "", describe(value)),
            )
            return False
        if one_line and has_line_break(value):
            self.problem(
                here, '"%s" must be on one line: it must not contain a line break (\\n or \\r).' % key
            )
            return False
        return True

    def choice(self, obj, key, path, choices, optional=False):
        here = "%s.%s" % (path, key)
        if key not in obj:
            if optional:
                return True
            return self.present(obj, key, path)
        value = obj[key]
        if not isinstance(value, str) or value not in choices:
            self.problem(
                here, '"%s" must be one of %s, but it is %s.' % (key, _quoted(choices), describe(value))
            )
            return False
        return True

    def integer(self, obj, key, path, minimum=1):
        here = "%s.%s" % (path, key)
        if not self.present(obj, key, path):
            return False
        value = obj[key]
        if not is_integer(value) or value < minimum:
            self.problem(
                here,
                '"%s" must be an integer of at least %d (a number such as 3, not 3.0 and not "3"), '
                "but it is %s." % (key, minimum, describe(value)),
            )
            return False
        return True

    def level(self, obj, path):
        here = "%s.level" % path
        if not self.present(obj, "level", path):
            return False
        value = obj["level"]
        if value is None or (is_integer(value) and 1 <= value <= 4):
            return True
        self.problem(here, '"level" must be 1, 2, 3, 4 or null, but it is %s.' % describe(value))
        return False

    def objects(self, obj, key, path):
        here = "%s.%s" % (path, key)
        if not self.present(obj, key, path):
            return []
        value = obj[key]
        if not isinstance(value, list):
            self.problem(here, '"%s" must be a list, but it is %s.' % (key, describe(value)))
            return []
        found = []
        for index, item in enumerate(value):
            item_path = "%s[%d]" % (here, index)
            if isinstance(item, dict):
                found.append((item_path, item))
            else:
                self.problem(
                    item_path,
                    'Each entry of "%s" must be an object, but this one is %s.' % (key, describe(item)),
                )
        return found


    def evidence(self, obj, path, optional=False):
        here = "%s.evidence" % path
        if "evidence" not in obj:
            if not optional:
                self.problem(path, 'The field "evidence" is missing. Use an empty list when there is none.')
            return None
        value = obj["evidence"]
        if not isinstance(value, list):
            self.problem(here, '"evidence" must be a list of evidence objects, but it is %s.' % describe(value))
            return None
        types = []
        for index, item in enumerate(value):
            kind = self._evidence_item(item, "%s[%d]" % (here, index))
            if kind is not None:
                types.append(kind)
        return _Evidence(len(value), types)

    def _repo(self, item, path):
        if not self.text(item, "repo", path):
            return False
        names = self.reference.repo_names
        if item["repo"] not in names:
            self.problem(
                "%s.repo" % path,
                '"repo" is %s, which is not a repository of this candidate. Use one of the "name" '
                "values given to start: %s." % (shown(item["repo"]), _quoted(names) or "(none)"),
                kind="evidence",
            )
            return False
        return True

    def _quote(self, item, path, sources, source_name):
        quote = normalize(item["quote"])
        if quote and any(quote in source for source in sources):
            return
        self.problem(
            "%s.quote" % path,
            "The quote was not found in %s. A quote must be copied exactly (the comparison is "
            "case-sensitive; only differences in spaces, tabs and line breaks are ignored)." % source_name,
            kind="evidence",
        )

    def _evidence_item(self, item, path):
        if not isinstance(item, dict):
            self.problem(path, "An evidence entry must be an object, but this one is %s." % describe(item))
            return None
        if "type" not in item:
            self.problem(path, 'The field "type" is missing. It must be one of %s.' % _quoted(EVIDENCE_TYPES))
            return None
        kind = item["type"]
        if not isinstance(kind, str) or kind not in EVIDENCE_TYPES:
            self.problem(
                "%s.type" % path,
                '"type" must be one of %s, but it is %s.' % (_quoted(EVIDENCE_TYPES), describe(kind)),
            )
            return None
        if kind == "code":
            self._code(item, path)
        elif kind == "commit":
            self._commit(item, path)
        elif kind == "build":
            self._build(item, path)
        elif kind == "answer":
            self._answer(item, path)
        elif kind == "resume":
            if self.text(item, "quote", path):
                self._quote(item, path, [self.reference.resume_text()], "the resume text")
        else:
            if self.text(item, "quote", path):
                self._quote(item, path, [self.reference.job_description_text()], "the job description")
        return kind

    def _code(self, item, path):
        repo_right = self._repo(item, path)
        path_right = self.text(item, "path", path)
        start_right = self.integer(item, "start_line", path)
        end_right = self.integer(item, "end_line", path)
        if start_right and end_right and item["end_line"] < item["start_line"]:
            self.problem(
                "%s.end_line" % path,
                '"end_line" (%d) must not be smaller than "start_line" (%d).'
                % (item["end_line"], item["start_line"]),
            )
            return
        if not (repo_right and path_right and start_right and end_right):
            return
        reason = path_problem(item["path"])
        if reason is not None:
            self.problem(
                "%s.path" % path,
                '"path" is %s, which cannot be used: %s. Give the path from the repository root '
                'with / separators, for example "src/main.py".' % (shown(item["path"]), reason),
                kind="evidence",
            )
            return
        count, reason = self.reference.line_count(item["repo"], item["path"])
        if count is None:
            self.problem(
                "%s.path" % path,
                'The file %s in the repo "%s" cannot be cited: %s. Paths are checked against '
                "the files committed on main, not against the working folder."
                % (shown(item["path"]), item["repo"], reason),
                kind="evidence",
            )
            return
        if item["end_line"] > count:
            self.problem(
                path,
                'Lines %d to %d were cited, but the file %s in the repo "%s" has %d line%s. '
                "Line numbers start at 1."
                % (
                    item["start_line"], item["end_line"], shown(item["path"]),
                    item["repo"], count, "" if count == 1 else "s",
                ),
                kind="evidence",
            )

    def _commit(self, item, path):
        repo_right = self._repo(item, path)
        if not self.present(item, "commit", path):
            return
        if not is_commit_id(item["commit"]):
            self.problem(
                "%s.commit" % path,
                '"commit" must be a commit id of 7 to 40 lowercase hexadecimal characters, '
                "but it is %s." % describe(item["commit"]),
            )
            return
        if not repo_right:
            return
        reason = self.reference.commit_problem(item["repo"], item["commit"])
        if reason is not None:
            self.problem(
                "%s.commit" % path,
                'The commit "%s" does not resolve in the repo "%s": %s.'
                % (item["commit"], item["repo"], reason),
                kind="evidence",
            )

    def _build(self, item, path):
        repo_right = self._repo(item, path)
        if "quote" not in item:
            return
        if self.text(item, "quote", path) and repo_right:
            self._quote(
                item, path, self.reference.build_texts(item["repo"]),
                'the build log or the run output of the repo "%s"' % item["repo"],
            )

    def _answer(self, item, path):
        turn_right = self.integer(item, "turn", path)
        quote_right = self.text(item, "quote", path)
        if not (turn_right and quote_right):
            return
        turn = item["turn"]
        if turn not in self.answers:
            recorded = len(self.answers)
            if recorded == 0:
                detail = "no answer has been recorded yet at this point of the interview"
            else:
                detail = "only %d answer%s been recorded at this point of the interview" % (
                    recorded, " has" if recorded == 1 else "s have"
                )
            self.problem(
                "%s.turn" % path,
                "Turn %d cannot be cited: %s. A reply can only cite answers that were already "
                "recorded." % (turn, detail),
                kind="evidence",
            )
            return
        answer = self.answers[turn]
        if not isinstance(answer, str) or normalize(answer) == "":
            self.problem(
                "%s.quote" % path,
                "The answer of turn %d is empty, so nothing can be quoted from it." % turn,
                kind="evidence",
            )
            return
        self._quote(item, path, [normalize(answer)], "the candidate's answer of turn %d" % turn)


    def need_evidence(self, found, path, what):
        if found is not None and found.count == 0:
            self.problem(
                "%s.evidence" % path,
                "%s needs at least one evidence object, but \"evidence\" is empty." % what,
                kind="evidence",
            )

    def pair(self, found, path, what, conversation):
        if found is None:
            return
        if not found.has_repository():
            self.warning(path, "%s: %s" % (what, _NO_REPOSITORY))
        if conversation and not found.has_conversation():
            self.warning(path, "%s: %s" % (what, _NO_CONVERSATION))


def _projects(check, value, path):
    projects = check.objects(value, "projects", path)
    names = set()
    repos = set()
    for item_path, project in projects:
        if check.text(project, "name", item_path):
            if project["name"] in names:
                check.problem(
                    "%s.name" % item_path,
                    "The project name %s is used more than once. Project names must be unique."
                    % shown(project["name"]),
                )
            names.add(project["name"])
        if check.text(project, "repo", item_path, nullable=True) and project["repo"] is not None:
            repo = project["repo"]
            if repo not in check.reference.repo_names:
                check.problem(
                    "%s.repo" % item_path,
                    '"repo" is %s, which is not a repository of this candidate. Use one of the '
                    '"name" values given to start (%s), or null when the project has no repository.'
                    % (shown(repo), _quoted(check.reference.repo_names) or "none"),
                )
            elif repo in repos:
                check.problem(
                    "%s.repo" % item_path,
                    'The repo "%s" is used by more than one project. Each repo can belong to one '
                    "project only." % repo,
                )
            repos.add(repo)
    return projects


def _validate_brief(check, value, build_status):
    check.text(value, "summary", "$")
    for path, project in _projects(check, value, "$"):
        check.text(project, "overview", path)
        check.text(project, "relevance", path)
        if check.choice(project, "build_status", path, BUILD_STATUSES):
            repo = project.get("repo")
            if repo is None and "repo" in project:
                expected = "unknown"
            else:
                expected = build_status.get(repo) if isinstance(repo, str) else None
            if expected is not None and project["build_status"] != expected:
                if repo is None:
                    reason = 'it must be "unknown" because "repo" is null'
                else:
                    reason = 'the build result of the repo "%s" given to start has the status "%s"' % (
                        repo, expected
                    )
                check.problem(
                    "%s.build_status" % path,
                    '"build_status" is "%s", but %s.' % (project["build_status"], reason),
                )
        for claim_path, claim in check.objects(project, "claims", path):
            check.text(claim, "claim", claim_path)
            status_right = check.choice(claim, "status", claim_path, CLAIM_STATUSES)
            found = check.evidence(claim, claim_path)
            if status_right and claim["status"] in ("verified", "contradicted"):
                what = 'A claim with the status "%s"' % claim["status"]
                check.need_evidence(found, claim_path, what)
                check.pair(found, claim_path, what, conversation=False)
        for statement_path, statement in check.objects(project, "statements", path):
            check.text(statement, "text", statement_path)
            found = check.evidence(statement, statement_path)
            check.need_evidence(found, statement_path, "A statement")
            check.pair(found, statement_path, "A statement", conversation=False)
    for path, step in check.objects(value, "plan", "$"):
        check.choice(step, "area", path, AREAS)
        check.text(step, "focus", path)


def _validate_suggestion(check, value):
    check.text(value, "question", "$", nullable=True, one_line=True)
    check.text(value, "reason", "$", one_line=True)
    check.choice(value, "area", "$", AREAS, optional=True)
    check.text(value, "project", "$", optional=True)
    check.evidence(value, "$", optional=True)


def _validate_feedback(check, value):
    check.text(value, "assessment", "$")
    check.text(value, "follow_up", "$", nullable=True)
    check.evidence(value, "$", optional=True)


def _validate_notes(check, value, answered):
    for group in NOTE_GROUPS:
        for path, note in check.objects(value, group, "$"):
            check.text(note, "text", path)
            found = check.evidence(note, path)
            if group != "unclear":
                what = 'A note under "%s"' % group
                check.need_evidence(found, path, what)
                check.pair(found, path, what, conversation=answered)


def _validate_report(check, value, answered):
    decided = False

    def verdict(obj, path, what):
        verdict_right = check.choice(obj, "verdict", path, VERDICTS)
        found = check.evidence(obj, path)
        if verdict_right and obj["verdict"] != "Inconclusive":
            label = '%s "%s"' % (what, obj["verdict"])
            check.need_evidence(found, path, label)
            check.pair(found, path, label, conversation=answered)
            return True
        return False

    def level(obj, path, what):
        level_right = check.level(obj, path)
        found = check.evidence(obj, path)
        if level_right and obj["level"] is not None:
            label = "%s with the level %d" % (what, obj["level"])
            check.need_evidence(found, path, label)
            check.pair(found, path, label, conversation=answered)
            return True
        return False

    decided = verdict(value, "$", "The verdict") or decided
    check.text(value, "summary", "$")
    for path, project in _projects(check, value, "$"):
        decided = verdict(project, path, "A project verdict") or decided
    if check.present(value, "skills", "$"):
        skills = value["skills"]
        if not isinstance(skills, dict):
            check.problem("$.skills", '"skills" must be an object, but it is %s.' % describe(skills))
        else:
            for area in SKILL_AREAS:
                path = "$.skills.%s" % area
                if not check.present(skills, area, "$.skills"):
                    continue
                skill = skills[area]
                if not isinstance(skill, dict):
                    check.problem(
                        path,
                        '"%s" must be an object with "level" and "evidence", but it is %s.'
                        % (area, describe(skill)),
                    )
                    continue
                decided = level(skill, path, 'The skill "%s"' % area) or decided
    for path, entry in check.objects(value, "job_fit", "$"):
        check.text(entry, "requirement", path)
        decided = level(entry, path, "A job fit entry") or decided
    for path, heuristic in check.objects(value, "heuristics", "$"):
        check.text(heuristic, "name", path)
        for key in ("raw_value", "threshold"):
            if check.present(heuristic, key, path):
                item = heuristic[key]
                if not (is_number(item) or is_text(item)):
                    check.problem(
                        "%s.%s" % (path, key),
                        '"%s" must be a number or text, but it is %s.' % (key, describe(item)),
                    )
        check.text(heuristic, "verdict", path)
        check.text(heuristic, "source", path)
    if decided and not answered:
        check.warning(
            "$",
            'The report gives an "Author" or "Not Author" verdict or a level, but no answer was '
            "recorded in this interview.",
        )


def validate_transcript(transcript, reference):
    problems = []
    warnings = []
    counts = {}
    answers = {}
    turn = 0
    build_status = {}
    for call in transcript.get("calls", []):
        method = call.get("method")
        counts[method] = counts.get(method, 0) + 1
        params = call.get("params")
        if not isinstance(params, dict):
            params = {}
        if method == "start":
            results = params.get("build_results")
            for result in results if isinstance(results, list) else []:
                if isinstance(result, dict) and isinstance(result.get("repo"), str):
                    build_status[result["repo"]] = result.get("status")
        elif method == "asked":
            turn += 1
        elif method == "record":
            answers[turn] = params.get("candidate_answer", "")
        if call.get("error") is not None:
            continue
        check = _Checker("%s#%d" % (method, counts[method]), reference, answers, problems, warnings)
        result = call.get("result")
        if not isinstance(result, dict):
            check.problem(
                "$",
                "The reply to %s must be a JSON object (a dict in Python), but it is %s.%s"
                % (
                    method, describe(result),
                    " Does the method end without a return statement?" if result is None else "",
                ),
            )
            continue
        if method == "start":
            _validate_brief(check, result, build_status)
        elif method == "suggest":
            _validate_suggestion(check, result)
        elif method == "record":
            _validate_feedback(check, result)
        elif method == "notes":
            _validate_notes(check, result, bool(answers))
        elif method == "report":
            _validate_report(check, result, bool(answers))
    run_warnings = transcript.get("run_warnings")
    for warning in run_warnings if isinstance(run_warnings, list) else []:
        if isinstance(warning, dict):
            warnings.append({
                "where": str(warning.get("where", "run")),
                "message": str(warning.get("message", "")),
            })
    return problems, warnings


def validate_ranking(result, candidate_ids):
    problems = []
    check = _Checker("rank#1", None, {}, problems, [])
    if not isinstance(result, dict):
        check.problem(
            "$",
            "The reply to rank must be a JSON object (a dict in Python), but it is %s.%s"
            % (describe(result), " Does the method end without a return statement?" if result is None else ""),
        )
        return problems
    seen = set()
    for path, entry in check.objects(result, "ranking", "$"):
        check.text(entry, "reason", path, one_line=True)
        if not check.present(entry, "candidate", path):
            continue
        candidate = entry["candidate"]
        if not isinstance(candidate, str) or candidate not in candidate_ids:
            check.problem(
                path + ".candidate",
                '"candidate" must be the id of one of the ranked candidates (%s), but it is %s.'
                % (_quoted(candidate_ids), describe(candidate)),
            )
        elif candidate in seen:
            check.problem(path + ".candidate", 'The candidate "%s" appears more than once.' % candidate)
        else:
            seen.add(candidate)
    if isinstance(result.get("ranking"), list):
        for candidate in candidate_ids:
            if candidate not in seen:
                check.problem(
                    "$.ranking",
                    'The candidate "%s" is missing. Every ranked candidate must appear exactly once.'
                    % candidate,
                )
    return problems
