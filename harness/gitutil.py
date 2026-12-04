import os
import shutil
import subprocess

from .errors import UsageError


def git_env():
    env = dict((key, value) for key, value in os.environ.items() if not key.startswith("GIT_"))
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_SYSTEM"] = os.devnull
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["LC_ALL"] = "C"
    return env


def require_git():
    if shutil.which("git") is None:
        raise UsageError(
            "git was not found on the PATH. The harness needs git to unpack the "
            "candidate repositories. Install git and try again."
        )


def git(args, cwd=None):
    command = ["git"] + list(args)
    try:
        return subprocess.run(
            command,
            cwd=cwd,
            env=git_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
    except (OSError, ValueError) as exc:
        reason = ("git could not be started: %s" % exc).encode("utf-8", "replace")
        return subprocess.CompletedProcess(command, 127, b"", reason)


def git_text(args, cwd=None):
    done = git(args, cwd=cwd)
    return (
        done.returncode,
        done.stdout.decode("utf-8", "replace"),
        done.stderr.decode("utf-8", "replace"),
    )


def clone_bundle(bundle, dest, bare=False):
    if bare:
        args = ["-c", "core.logAllRefUpdates=false", "clone", "--bare", "--template=", bundle, dest]
    else:
        args = [
            "-c", "core.logAllRefUpdates=false", "clone", "--template=",
            "-c", "core.logAllRefUpdates=false", bundle, dest,
        ]
    code, _out, err = git_text(args)
    if code != 0:
        return "git could not clone it: " + (err.strip() or "exit code %d" % code)
    if bare:
        code, _out, err = git_text(["--git-dir", dest, "remote", "remove", "origin"])
    else:
        code, _out, err = git_text(["-C", dest, "remote", "remove", "origin"])
    if code != 0:
        return "git could not remove the remote: " + (err.strip() or "exit code %d" % code)
    return None
