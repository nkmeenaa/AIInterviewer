import json
import os
import re
import shutil
import stat
import tempfile

from .errors import UsageError
from .gitutil import clone_bundle, git_text

_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_REPO_NAME_PATTERN = re.compile(r"[a-z0-9-]+")
_STATUSES = ("success", "failure")


def _is_text(value):
    return isinstance(value, str) and re.search(r"\S", value) is not None


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


class Candidate(object):

    def __init__(self, folder, data):
        self.folder = folder
        self.id = data["id"]
        self.repos = data["repos"]
        self.build_results = data["build_results"]

    def path(self, relative):
        return os.path.join(self.folder, *relative.split("/"))


def read_candidate(folder):
    problems = []
    folder = os.path.abspath(folder)
    json_path = os.path.join(folder, "candidate.json")
    if not os.path.isfile(json_path):
        return None, ["candidate.json is missing."]
    try:
        with open(json_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, RecursionError) as exc:
        return None, ["candidate.json cannot be read as JSON: %s" % exc]
    if not isinstance(data, dict):
        return None, ["candidate.json must hold a JSON object."]

    usable = True

    cid = data.get("id")
    if not (isinstance(cid, str) and _ID_PATTERN.fullmatch(cid)):
        problems.append('candidate.json: "id" must be text made of letters, digits, "_" and "-".')
        usable = False

    resume = data.get("resume")
    if not isinstance(resume, dict):
        problems.append('candidate.json: "resume" must be an object with "pdf" and "text".')
    else:
        if resume.get("pdf") != "resume.pdf":
            problems.append('candidate.json: "resume.pdf" must be the text "resume.pdf".')
        if resume.get("text") != "resume.txt":
            problems.append('candidate.json: "resume.text" must be the text "resume.txt".')
    if data.get("job_description") != "job_description.md":
        problems.append('candidate.json: "job_description" must be the text "job_description.md".')

    for name in ("resume.pdf", "resume.txt", "job_description.md"):
        if not os.path.isfile(os.path.join(folder, name)):
            problems.append("%s is missing." % name)
    pdf_path = os.path.join(folder, "resume.pdf")
    if os.path.isfile(pdf_path):
        try:
            with open(pdf_path, "rb") as handle:
                head = handle.read(5)
        except OSError as exc:
            head = b""
            problems.append("resume.pdf cannot be read: %s" % exc)
        else:
            if head != b"%PDF-":
                problems.append('resume.pdf is not a PDF file: it does not start with "%PDF-".')

    names = []
    repos = data.get("repos")
    if not isinstance(repos, list):
        problems.append('candidate.json: "repos" must be a list.')
        usable = False
        repos = []
    for index, repo in enumerate(repos):
        where = "candidate.json: repos[%d]" % index
        if not isinstance(repo, dict):
            problems.append("%s must be an object." % where)
            usable = False
            continue
        name = repo.get("name")
        if not (isinstance(name, str) and _REPO_NAME_PATTERN.fullmatch(name)):
            problems.append(
                '%s: "name" must be text made of lowercase letters, digits and hyphens.' % where
            )
            usable = False
            continue
        if name in names:
            problems.append('%s: the name "%s" is used more than once.' % (where, name))
            usable = False
            continue
        names.append(name)
        if not _is_text(repo.get("url")):
            problems.append('%s: "url" must be text.' % where)
            usable = False
        expected = "repos/%s.bundle" % name
        if repo.get("bundle") != expected:
            problems.append('%s: "bundle" must be "%s".' % (where, expected))
            usable = False
        elif not os.path.isfile(os.path.join(folder, "repos", name + ".bundle")):
            problems.append("%s is missing." % expected)
            usable = False

    seen = []
    results = data.get("build_results")
    if not isinstance(results, list):
        problems.append('candidate.json: "build_results" must be a list.')
        usable = False
        results = []
    for index, result in enumerate(results):
        where = "candidate.json: build_results[%d]" % index
        if not isinstance(result, dict):
            problems.append("%s must be an object." % where)
            usable = False
            continue
        repo = result.get("repo")
        if not isinstance(repo, str) or repo not in names:
            problems.append('%s: "repo" must be the name of one entry of "repos".' % where)
            usable = False
            continue
        if repo in seen:
            problems.append('%s: there is more than one build result for "%s".' % (where, repo))
            usable = False
            continue
        seen.append(repo)
        before = len(problems)
        status = result.get("status")
        if status not in _STATUSES:
            problems.append('%s: "status" must be "success" or "failure".' % where)
        for key in ("environment", "build_command"):
            if not _is_text(result.get(key)):
                problems.append('%s: "%s" must be text.' % (where, key))
        code = result.get("build_exit_code")
        if not _is_int(code):
            problems.append('%s: "build_exit_code" must be an integer.' % where)
        elif status in _STATUSES and (status == "success") != (code == 0):
            problems.append(
                '%s: "status" must be "success" exactly when "build_exit_code" is 0.' % where
            )
        log = "build_results/%s/build.log" % repo
        if result.get("build_log") != log:
            problems.append('%s: "build_log" must be "%s".' % (where, log))
        elif not os.path.isfile(os.path.join(folder, "build_results", repo, "build.log")):
            problems.append("%s is missing." % log)
        output = "build_results/%s/run_output.txt" % repo
        output_file = os.path.join(folder, "build_results", repo, "run_output.txt")
        if status == "success":
            if not _is_text(result.get("run_command")):
                problems.append(
                    '%s: "run_command" must be text when the build succeeded.' % where
                )
            if not _is_int(result.get("run_exit_code")):
                problems.append(
                    '%s: "run_exit_code" must be an integer when the build succeeded.' % where
                )
            if result.get("run_output") != output:
                problems.append(
                    '%s: "run_output" must be "%s" when the build succeeded.' % (where, output)
                )
            elif not os.path.isfile(output_file):
                problems.append("%s is missing." % output)
        elif status == "failure":
            for key in ("run_command", "run_exit_code", "run_output"):
                if key not in result or result[key] is not None:
                    problems.append('%s: "%s" must be null when the build failed.' % (where, key))
            if os.path.lexists(output_file):
                problems.append("%s must not exist when the build failed." % output)
        if len(problems) != before:
            usable = False
    for name in names:
        if name not in seen:
            problems.append('candidate.json: "build_results" has no entry for the repo "%s".' % name)
            usable = False

    if not usable:
        return None, problems
    return Candidate(folder, data), problems


def check_bundle_heads(bundle):
    code, out, err = git_text(["bundle", "list-heads", bundle])
    if code != 0:
        return "git cannot read it as a bundle: " + (err.strip() or "exit code %d" % code)
    heads = {}
    for line in out.splitlines():
        parts = line.split(" ", 1)
        if len(parts) == 2:
            heads[parts[1].strip()] = parts[0]
    if sorted(heads) != ["HEAD", "refs/heads/main"]:
        return (
            "it must list exactly HEAD and refs/heads/main, but it lists: %s. Create it with "
            '"git bundle create <name>.bundle HEAD main" from a repository whose HEAD is main.'
            % (", ".join(sorted(heads)) or "nothing")
        )
    if heads["HEAD"] != heads["refs/heads/main"]:
        return "its HEAD is not the tip of main."
    return None


def check_clone(clone):
    code, out, _err = git_text(["-C", clone, "symbolic-ref", "--quiet", "HEAD"])
    if code != 0 or out.strip() != "refs/heads/main":
        return "a clone of it does not have the branch main checked out."
    code, out, _err = git_text(["-C", clone, "rev-list", "--count", "main"])
    if code != 0 or not out.strip().isdigit() or int(out.strip()) < 1:
        return "a clone of it has no commit on main."
    code, out, _err = git_text(["-C", clone, "ls-tree", "-r", "--name-only", "main"])
    if code != 0 or not out.strip():
        return "a clone of it has no file on main."
    return None


def check_bundles(candidate):
    problems = []
    scratch = tempfile.mkdtemp(prefix="harness-candidate-")
    try:
        for repo in candidate.repos:
            bundle = candidate.path(repo["bundle"])
            problem = check_bundle_heads(bundle)
            if problem is None:
                clone = os.path.join(scratch, repo["name"])
                problem = clone_bundle(bundle, clone)
                if problem is None:
                    problem = check_clone(clone)
            if problem is not None:
                problems.append("%s: %s" % (repo["bundle"], problem))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return problems


def validate_candidate_folder(folder):
    if not os.path.isdir(folder):
        return ["it is not a folder."]
    candidate, problems = read_candidate(folder)
    if candidate is not None:
        problems = problems + check_bundles(candidate)
    return problems


def load_candidate(folder):
    if not os.path.isdir(folder):
        raise UsageError(
            "The candidate folder %s does not exist. Pass a folder such as "
            "candidates/candidate_01 with --candidate (or candidate=...), or set "
            "HARNESS_CANDIDATE." % folder
        )
    candidate, problems = read_candidate(folder)
    if problems or candidate is None:
        raise UsageError(
            "The candidate folder %s is not valid:\n%s"
            % (folder, "\n".join("  - " + text for text in problems))
        )
    return candidate


def start_params(candidate, data_root, interview_mode="copilot"):

    def at(*parts):
        return "/".join([data_root.rstrip("/")] + list(parts))

    results = []
    for result in candidate.build_results:
        built = result["status"] == "success"
        results.append({
            "repo": result["repo"],
            "status": result["status"],
            "environment": result["environment"],
            "build_command": result["build_command"],
            "build_exit_code": result["build_exit_code"],
            "build_log_path": at("build_results", result["repo"], "build.log"),
            "run_command": result["run_command"] if built else None,
            "run_exit_code": result["run_exit_code"] if built else None,
            "run_output_path": at("build_results", result["repo"], "run_output.txt") if built else None,
        })
    return {
        "resume": {"pdf_path": at("resume.pdf"), "text_path": at("resume.txt")},
        "repos": [
            {"name": repo["name"], "url": repo["url"], "path": at("repos", repo["name"])}
            for repo in candidate.repos
        ],
        "job_description": {"path": at("job_description.md")},
        "build_results": results,
        "mode": interview_mode,
    }


def _make_readable(root):

    def widen(path):
        if os.path.islink(path):
            return
        mode = stat.S_IMODE(os.lstat(path).st_mode)
        wanted = mode | 0o444
        if os.path.isdir(path) or mode & 0o111:
            wanted |= 0o111
        if wanted != mode:
            os.chmod(path, wanted)

    widen(root)
    for folder, dirs, files in os.walk(root):
        for name in dirs + files:
            widen(os.path.join(folder, name))


def prepare_run_folder(candidate, run_dir, job_description=None):
    data = os.path.join(run_dir, "data")
    reference = os.path.join(run_dir, "reference")
    for root in (data, reference):
        os.makedirs(os.path.join(root, "repos"))
        os.makedirs(os.path.join(root, "build_results"))
    shutil.copyfile(candidate.path("resume.pdf"), os.path.join(data, "resume.pdf"))
    for root in (data, reference):
        shutil.copyfile(candidate.path("resume.txt"), os.path.join(root, "resume.txt"))
        shutil.copyfile(
            job_description or candidate.path("job_description.md"),
            os.path.join(root, "job_description.md"),
        )
        for result in candidate.build_results:
            target = os.path.join(root, "build_results", result["repo"])
            os.makedirs(target)
            shutil.copyfile(candidate.path(result["build_log"]), os.path.join(target, "build.log"))
            if result["status"] == "success":
                shutil.copyfile(
                    candidate.path(result["run_output"]), os.path.join(target, "run_output.txt")
                )
    problems = []
    for repo in candidate.repos:
        bundle = candidate.path(repo["bundle"])
        clone = os.path.join(data, "repos", repo["name"])
        problem = check_bundle_heads(bundle)
        if problem is None:
            problem = clone_bundle(bundle, clone)
        if problem is None:
            problem = check_clone(clone)
        if problem is None:
            problem = clone_bundle(
                bundle, os.path.join(reference, "repos", repo["name"] + ".git"), bare=True
            )
        if problem is not None:
            problems.append("%s: %s" % (repo["bundle"], problem))
    if problems:
        raise UsageError(
            "The candidate folder %s is not valid:\n%s"
            % (candidate.folder, "\n".join("  - " + text for text in problems))
        )
    _make_readable(data)
    return data, reference
