import json
import math
import os
import queue
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
import types

from . import limits
from .console import emit, emit_error
from .errors import SystemFailure, UsageError

METHODS = ("start", "suggest", "asked", "record", "notes", "report", "rank")


def _limit_message(method, limit):
    return "%s did not reply within its limit of %s seconds." % (method, _plain(limit))


def _plain(number):
    return ("%g" % number) if isinstance(number, float) else str(number)


def nested_too_deeply(value):
    most = limits.MAX_NESTING
    stack = [(value, 1)]
    while stack:
        item, level = stack.pop()
        if isinstance(item, dict):
            children = item.values()
        elif isinstance(item, list):
            children = item
        else:
            continue
        if level > most:
            return True
        stack.extend((child, level + 1) for child in children)
    return False


_JSON_STRING = re.compile(rb'"[^"\\]*(?:\\.[^"\\]*)*"?', re.DOTALL)
_BRACKET = re.compile(rb"[\[\]{}]")


def line_nested_too_deeply(line):
    most = limits.MAX_NESTING + 1
    depth = 0
    for bracket in _BRACKET.findall(_JSON_STRING.sub(b"", line)):
        if bracket in b"[{":
            depth += 1
            if depth > most:
                return True
        else:
            depth -= 1
    return False


MAX_ERROR_TEXT = 2000


def _cut(text):
    if len(text) <= MAX_ERROR_TEXT:
        return text
    return text[:MAX_ERROR_TEXT] + "... (shortened, it has %d characters)" % len(text)


def error_text(error):
    name = type(error).__name__
    for show in (str, repr):
        try:
            text = show(error)
        except BaseException:
            continue
        if isinstance(text, str):
            return "%s: %s" % (name, _cut(text))
    return "%s (its message could not be read)" % name


def _nesting_message(method, what):
    return (
        "%s is nested too deeply. Objects and lists may be nested at most %d levels deep."
        % (what % method, limits.MAX_NESTING)
    )


_LOADED_MODULES = set()


def class_factory(spec):
    path, colon, class_name = spec.rpartition(":")
    if not colon or not path or not class_name:
        raise UsageError(
            '--class needs a file and a class name, for example --class my_copilot.py:MyCopilot. '
            "Got: %s" % spec
        )
    if not os.path.isfile(path):
        raise UsageError("The file %s given with --class does not exist." % path)
    path = os.path.abspath(path)

    def create():
        folder = os.path.dirname(path)
        if folder in sys.path:
            sys.path.remove(folder)
        sys.path.insert(0, folder)
        name = os.path.splitext(os.path.basename(path))[0]
        if name in sys.modules and name not in _LOADED_MODULES:
            name = "harness_loaded_" + name
        with open(path, "rb") as handle:
            code = compile(handle.read(), path, "exec")
        module = types.ModuleType(name)
        module.__file__ = path
        sys.modules[name] = module
        _LOADED_MODULES.add(name)
        exec(code, module.__dict__)
        if not hasattr(module, class_name):
            raise SystemFailure(
                "system", "The file %s defines nothing named %s." % (path, class_name)
            )
        return getattr(module, class_name)()

    return create


class ClassSystem(object):
    mode = "class"

    def __init__(self, copilot=None, factory=None):
        self._copilot = copilot
        self._factory = factory
        self._jobs = queue.Queue()
        self._thread = None
        self._abandoned = False

    def _work(self):
        while True:
            job = self._jobs.get()
            if job is None:
                return
            function, box, done = job
            try:
                box["value"] = function()
            except BaseException as exc:
                box["error"] = exc
                box["trace"] = traceback.format_exc()
            finally:
                done.set()

    def _invoke(self, method, params):
        if self._copilot is None and self._factory is not None:
            try:
                self._copilot = self._factory()
            except SystemFailure:
                raise
            except BaseException as exc:
                raise SystemFailure(
                    "system",
                    "The copilot object could not be created: %s" % error_text(exc),
                )
        function = getattr(self._copilot, method, None)
        if not callable(function):
            raise SystemFailure(
                "system",
                'The copilot object has no method "%s". It needs these seven methods: %s.'
                % (method, ", ".join(METHODS)),
            )
        return function(**params)

    def call(self, method, params, limit, lenient):
        if self._thread is None:
            self._thread = threading.Thread(target=self._work, name="harness-copilot", daemon=True)
            self._thread.start()
        box = {}
        done = threading.Event()
        started = time.monotonic()
        self._jobs.put((lambda: self._invoke(method, params), box, done))
        late = False
        try:
            if not done.wait(limit):
                if not lenient:
                    self._abandoned = True
                    emit(
                        "The harness stopped waiting for %s. Python cannot stop a running method, "
                        "so it may keep running in the background until this process or notebook "
                        "kernel ends." % method
                    )
                    raise SystemFailure(
                        "limit", _limit_message(method, limit), time.monotonic() - started
                    )
                late = True
                emit(
                    "%s is over its limit of %s seconds. Lenient mode: still waiting for it."
                    % (method, _plain(limit))
                )
                done.wait()
        except KeyboardInterrupt:
            self._abandoned = True
            raise
        seconds = time.monotonic() - started
        if "error" in box:
            error = box["error"]
            if isinstance(error, SystemFailure):
                raise SystemFailure(error.kind, error.message, seconds)
            emit_error(box["trace"].rstrip("\n"))
            raise SystemFailure(
                "system", "%s raised %s" % (method, error_text(error)), seconds
            )
        try:
            value = json.loads(json.dumps(box["value"], allow_nan=False))
            too_deep = nested_too_deeply(value)
        except RecursionError:
            too_deep = True
        except (TypeError, ValueError) as exc:
            raise SystemFailure(
                "system",
                "%s returned a value that cannot be written as JSON: %s. Return only dicts, lists, "
                "strings, finite numbers, booleans and None." % (method, exc),
                seconds,
            )
        if too_deep:
            raise SystemFailure(
                "system", _nesting_message(method, "The value returned by %s"), seconds
            )
        if method == "asked" and value is None:
            value = {}
        return value, seconds, late

    def finish(self, method="report"):
        self.stop()
        return [], None

    def stop(self):
        if self._thread is not None and not self._abandoned:
            self._jobs.put(None)
            self._thread.join(timeout=5)
        self._thread = None
        self._abandoned = True


def container_name():
    return "skit-" + secrets.token_hex(6)


def docker_command(image, data_dir, name, gpus=False):
    command = [
        "docker", "run", "--rm", "-i", "--name", name, "--network", "none", "--pull", "never",
        "-v", "%s:/data:ro" % data_dir,
    ]
    if gpus:
        command += ["--gpus", "all"]
    command.append(image)
    return command


def split_command(text):
    try:
        args = shlex.split(text)
    except ValueError as exc:
        raise UsageError("The command given with --cmd cannot be split: %s" % exc)
    if not args:
        raise UsageError("The command given with --cmd is empty.")
    if shutil.which(args[0]) is None:
        if os.path.isfile(args[0]):
            raise UsageError(
                'The file "%s" given with --cmd exists, but it cannot be started as a program. '
                'Put its interpreter first, for example --cmd "python3 my_copilot.py" or '
                '--cmd "node copilot.js", or make the file executable (chmod +x) and give its '
                "path with a folder, for example ./%s." % (args[0], os.path.basename(args[0]))
            )
        raise UsageError(
            'The program "%s" given with --cmd was not found. Check the spelling, or give its '
            "full path." % args[0]
        )
    return args


class _WriteFailed(object):
    pass


_POLL_SECONDS = 0.1
_EXIT_GRACE_SECONDS = 1.0


def _reject_constant(name):
    raise ValueError("%s is not allowed in JSON" % name)


def _all_finite(value):
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, float):
            if not math.isfinite(item):
                return False
        elif isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, dict):
            stack.extend(item.values())
    return True


def _clean(line):
    if line.endswith(b"\n"):
        line = line[:-1]
    if line.endswith(b"\r"):
        line = line[:-1]
    return line


def _shown(line):
    text = line[:200].decode("utf-8", "backslashreplace")
    return json.dumps(text) + (" (shortened)" if len(line) > 200 else "")


class ProcessSystem(object):
    def __init__(self, args, mode, stderr_path, container=None):
        self.mode = mode
        self._container = container
        self._stderr_path = stderr_path
        self._lines = queue.Queue()
        self._writer = None
        self._started = False
        self._stopped = False
        self._stderr_file = open(stderr_path, "wb")
        try:
            self._proc = subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
            )
        except OSError as exc:
            self._stderr_file.close()
            raise UsageError("The system could not be started (%s): %s" % (args[0], exc))
        self._launched = time.monotonic()
        self._stdout_thread = threading.Thread(target=self._read_stdout, daemon=True)
        self._stderr_thread = threading.Thread(target=self._read_stderr, daemon=True)
        self._stdout_thread.start()
        self._stderr_thread.start()


    def _read_stdout(self):
        try:
            for line in iter(self._proc.stdout.readline, b""):
                self._lines.put(line)
        except (OSError, ValueError):
            pass
        self._lines.put(None)

    def _read_stderr(self):
        try:
            descriptor = self._proc.stderr.fileno()
            while True:
                chunk = os.read(descriptor, 65536)
                if not chunk:
                    break
                self._stderr_file.write(chunk)
                self._stderr_file.flush()
        except (OSError, ValueError):
            pass

    def _send(self, payload):
        def write():
            try:
                self._proc.stdin.write(payload)
                self._proc.stdin.flush()
            except (OSError, ValueError):
                self._lines.put(_WriteFailed())

        self._writer = threading.Thread(target=write, daemon=True)
        self._writer.start()


    def _gone(self, method, fragment=None):
        try:
            code = self._proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            code = None
        self._stderr_thread.join(timeout=2)
        if code is None:
            text = "The system closed its standard output before replying to %s." % method
        else:
            text = "The system exited (exit code %d) before replying to %s." % (code, method)
        if fragment is not None:
            text += (
                " It had written the start of a reply line, without the line end: %s."
                % _shown(fragment)
            )
        tail = self._stderr_tail()
        if tail:
            text += " The last lines of its standard error were: " + tail
        else:
            text += " It wrote nothing to standard error."
        return text

    def _stderr_tail(self):
        try:
            with open(self._stderr_path, "rb") as handle:
                data = handle.read()
        except OSError:
            return ""
        lines = [line.strip() for line in data.decode("utf-8", "replace").splitlines() if line.strip()]
        tail = " | ".join(lines[-5:])
        return tail if len(tail) <= 600 else "..." + tail[-600:]

    def _reject_unrequested(self, method):
        while True:
            try:
                item = self._lines.get_nowait()
            except queue.Empty:
                return
            if isinstance(item, _WriteFailed):
                continue
            if item is None:
                raise SystemFailure("system", self._gone(method))
            if _clean(item):
                raise SystemFailure(
                    "protocol",
                    "The system wrote a line to standard output that is not the reply to a "
                    "request: %s. Write exactly one reply line per request, and send logs to "
                    "standard error." % _shown(_clean(item)),
                )

    def _parse(self, method, line, seconds, ended=True):
        if line_nested_too_deeply(line):
            raise SystemFailure("protocol", _nesting_message(method, "The reply to %s"), seconds)
        try:
            text = line.decode("utf-8")
        except UnicodeDecodeError:
            if not ended:
                raise SystemFailure("system", self._gone(method, line), seconds)
            raise SystemFailure(
                "protocol",
                "The reply to %s is not valid UTF-8: %s." % (method, _shown(line)),
                seconds,
            )
        try:
            reply = json.loads(text, parse_constant=_reject_constant)
            if not _all_finite(reply):
                raise ValueError("a number is too large")
        except ValueError as exc:
            if not ended:
                raise SystemFailure("system", self._gone(method, line), seconds)
            raise SystemFailure(
                "protocol",
                "The reply to %s is not valid JSON (%s): %s. A reply must be one JSON object on "
                "one line, so do not pretty-print it. Standard output is reserved for replies; "
                "send logs to standard error." % (method, exc, _shown(line)),
                seconds,
            )
        if not isinstance(reply, dict):
            raise SystemFailure(
                "protocol",
                'The reply to %s must be a JSON object such as {"result": {...}}, but it is: %s.'
                % (method, _shown(line)),
                seconds,
            )
        has_result = "result" in reply
        has_error = "error" in reply
        if has_result == has_error:
            raise SystemFailure(
                "protocol",
                'The reply to %s must have exactly one of "result" and "error", but it has %s: %s.'
                % (method, "both" if has_result else "neither", _shown(line)),
                seconds,
            )
        if has_error:
            error = reply["error"]
            message = error.get("message") if isinstance(error, dict) else None
            if not isinstance(message, str):
                message = json.dumps(error, ensure_ascii=True)
            raise SystemFailure(
                "system", "The system replied to %s with an error: %s" % (method, _cut(message)),
                seconds,
            )
        value = reply["result"]
        if method == "asked" and value is None:
            value = {}
        return value

    def call(self, method, params, limit, lenient):
        self._reject_unrequested(method)
        if method in ("start", "rank") and not self._started:
            started = self._launched
        else:
            started = time.monotonic()
        self._started = True
        request = json.dumps({"method": method, "params": params}, ensure_ascii=True) + "\n"
        self._send(request.encode("ascii"))
        deadline = started + limit
        late = False
        exited = None
        while True:
            now = time.monotonic()
            if exited is None and self._proc.poll() is not None:
                exited = now
            if exited is not None and now - exited >= _EXIT_GRACE_SECONDS:
                raise SystemFailure("system", self._gone(method), now - started)
            if not late and now >= deadline:
                if not lenient:
                    self.stop()
                    raise SystemFailure("limit", _limit_message(method, limit), now - started)
                late = True
                emit(
                    "%s is over its limit of %s seconds. Lenient mode: still waiting for it."
                    % (method, _plain(limit))
                )
            wait = _POLL_SECONDS if late else min(_POLL_SECONDS, deadline - now)
            try:
                item = self._lines.get(timeout=max(0.0, wait))
            except queue.Empty:
                continue
            if item is None or isinstance(item, _WriteFailed):
                raise SystemFailure("system", self._gone(method), time.monotonic() - started)
            line = _clean(item)
            if line:
                break
        seconds = time.monotonic() - started
        return self._parse(method, line, seconds, item.endswith(b"\n")), seconds, late


    def _close_stdin(self):
        if self._writer is not None:
            self._writer.join(timeout=1)
            if self._writer.is_alive():
                return False
        try:
            self._proc.stdin.close()
        except (OSError, ValueError):
            pass
        return True

    def finish(self, method="report"):
        warnings = []
        self._close_stdin()
        try:
            code = self._proc.wait(timeout=limits.EXIT_LIMIT_SECONDS)
        except subprocess.TimeoutExpired:
            warnings.append(
                "The system did not exit within %s seconds after %s. It must exit by itself "
                "when its standard input is closed. The harness stopped it."
                % (_plain(limits.EXIT_LIMIT_SECONDS), method)
            )
        else:
            if code != 0:
                warnings.append(
                    "The system exited with code %d after %s. Exit with code 0 when standard "
                    "input is closed." % (code, method)
                )
        self.stop()
        extra = None
        while extra is None:
            try:
                item = self._lines.get_nowait()
            except queue.Empty:
                break
            if isinstance(item, bytes) and _clean(item):
                extra = _clean(item)
        if extra is None:
            return warnings, None
        return warnings, (
            "The system wrote a line to standard output that is not the reply to a request: %s. "
            "Write exactly one reply line per request, and send logs to standard error."
            % _shown(extra)
        )

    def _kill_group(self):
        try:
            os.killpg(self._proc.pid, signal.SIGKILL)
        except (OSError, AttributeError):
            if self._proc.poll() is None:
                self._proc.kill()
        self._proc.wait()

    def _docker_kill(self):
        try:
            return subprocess.run(
                ["docker", "kill", self._container],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=60,
                check=False,
            ).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def _kill(self):
        if self._container is None:
            self._kill_group()
            return
        if self._proc.poll() is not None:
            self._docker_kill()
            return
        for _attempt in range(20):
            killed = self._docker_kill()
            try:
                self._proc.wait(timeout=30 if killed else 0.5)
                return
            except subprocess.TimeoutExpired:
                if killed:
                    break
        self._kill_group()

    def stop(self):
        if self._stopped:
            return
        self._stopped = True
        self._kill()
        self._close_stdin()
        self._stdout_thread.join(timeout=2)
        self._stderr_thread.join(timeout=2)
        if not self._stdout_thread.is_alive():
            self._proc.stdout.close()
        if not self._stderr_thread.is_alive():
            self._proc.stderr.close()
            self._stderr_file.close()
