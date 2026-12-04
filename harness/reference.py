import os
import re

from .errors import UsageError
from .gitutil import git

_COMMIT_PATTERN = re.compile(r"[0-9a-f]{7,40}")
_SPACE_RUN = re.compile(r"[ \t\r\n]+")
_FILE_MODES = ("100644", "100755")
MAX_PATH_BYTES = 4096


def normalize(text):
    return _SPACE_RUN.sub(" ", text).strip(" ")


def is_commit_id(value):
    return isinstance(value, str) and _COMMIT_PATTERN.fullmatch(value) is not None


def path_problem(path):
    try:
        encoded = path.encode("utf-8")
    except UnicodeError:
        return "it is not valid Unicode text"
    if len(encoded) > MAX_PATH_BYTES:
        return "it is longer than %d bytes" % MAX_PATH_BYTES
    if "\0" in path:
        return "it must not contain a NUL character"
    if path.startswith("/"):
        return "it must be relative to the repository root, without a leading /"
    for segment in path.split("/"):
        if segment == "":
            return "it must not contain an empty segment (a doubled or trailing /)"
        if segment in (".", ".."):
            return 'it must not contain a "." or ".." segment'
    return None


class Reference(object):
    def __init__(self, run_dir):
        self.root = os.path.join(run_dir, "reference")
        if not os.path.isdir(self.root):
            raise UsageError(
                "%s has no reference/ folder, so evidence cannot be checked. "
                "Is it the output folder of a harness run?" % run_dir
            )
        repos = os.path.join(self.root, "repos")
        names = []
        if os.path.isdir(repos):
            for entry in sorted(os.listdir(repos)):
                if entry.endswith(".git") and os.path.isdir(os.path.join(repos, entry)):
                    names.append(entry[:-4])
        self.repo_names = names
        self._texts = {}
        self._blobs = {}
        self._commits = {}

    def _read_text(self, *parts):
        path = os.path.join(self.root, *parts)
        if path not in self._texts:
            try:
                with open(path, "rb") as handle:
                    self._texts[path] = normalize(handle.read().decode("utf-8", "replace"))
            except OSError:
                self._texts[path] = None
        return self._texts[path]

    def resume_text(self):
        return self._read_text("resume.txt") or ""

    def job_description_text(self):
        return self._read_text("job_description.md") or ""

    def build_texts(self, repo):
        texts = []
        for name in ("build.log", "run_output.txt"):
            text = self._read_text("build_results", repo, name)
            if text is not None:
                texts.append(text)
        return texts

    def _git(self, repo, args):
        git_dir = os.path.join(self.root, "repos", repo + ".git")
        return git(["--git-dir", git_dir, "--literal-pathspecs"] + args)

    def line_count(self, repo, path):
        key = (repo, path)
        if key not in self._blobs:
            self._blobs[key] = self._line_count(repo, path)
        return self._blobs[key]

    def _line_count(self, repo, path):
        listed = self._git(repo, ["ls-tree", "-z", "main", "--", path])
        entries = [entry for entry in listed.stdout.split(b"\0") if entry]
        entry_path = path.encode("utf-8")
        match = None
        for entry in entries:
            meta, _tab, name = entry.partition(b"\t")
            if name == entry_path:
                match = meta.split(b" ")
        if listed.returncode != 0 or match is None:
            return None, "there is no such file on the branch main"
        mode = match[0].decode("ascii", "replace")
        if mode not in _FILE_MODES:
            kinds = {"120000": "a symbolic link", "160000": "a submodule", "040000": "a directory"}
            return None, "it is %s, not a regular file" % kinds.get(mode, "not a regular file")
        blob = self._git(repo, ["cat-file", "blob", "main:" + path])
        if blob.returncode != 0:
            return None, "git could not read the file"
        lines = blob.stdout.split(b"\n")
        if lines[-1] == b"":
            lines.pop()
        return len(lines), None

    def commit_problem(self, repo, commit):
        key = (repo, commit)
        if key not in self._commits:
            self._commits[key] = self._commit_problem(repo, commit)
        return self._commits[key]

    def _commit_problem(self, repo, commit):
        found = self._git(repo, ["rev-parse", "--verify", "--quiet", commit + "^{commit}"])
        full = found.stdout.decode("ascii", "replace").strip()
        if found.returncode != 0 or not full:
            return "it does not name exactly one commit of this repository"
        reachable = self._git(repo, ["merge-base", "--is-ancestor", full, "main"])
        if reachable.returncode != 0:
            return "the commit is not part of the history of main"
        return None
