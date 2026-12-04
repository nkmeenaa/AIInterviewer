import os
import signal
import sys

from .cli import main
from .console import emit_error

_END_SIGNALS = [getattr(signal, name) for name in ("SIGTERM", "SIGHUP") if hasattr(signal, name)]


def _ended(signum, frame):
    for number in _END_SIGNALS:
        signal.signal(number, signal.SIG_IGN)
    raise KeyboardInterrupt()


def _flush_output():
    for stream, descriptor in ((sys.stdout, 1), (sys.stderr, 2)):
        try:
            stream.flush()
        except (AttributeError, OSError, ValueError):
            try:
                os.dup2(os.open(os.devnull, os.O_WRONLY), descriptor)
            except OSError:
                pass


if __name__ == "__main__":
    for _number in _END_SIGNALS:
        if signal.getsignal(_number) is not signal.SIG_IGN:
            signal.signal(_number, _ended)
    try:
        code = main()
    except KeyboardInterrupt:
        emit_error("harness: interrupted.")
        code = 130
    _flush_output()
    sys.exit(code)
