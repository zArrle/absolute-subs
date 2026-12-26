"""Where print() goes when there is no console window."""
import os
import sys
import threading
import time

from . import config


class Log:
    """A file, with the time before every line."""

    encoding = "utf-8"

    def __init__(self, path):
        self._path, self._file = path, None           # made when there is something to write
        self._lock, self._fresh = threading.Lock(), True

    def _open(self):
        os.makedirs(os.path.dirname(self._path), exist_ok=True)
        try:                              # the time before this one stays readable beside it
            os.replace(self._path, os.path.splitext(self._path)[0] + ".old.log")
        except OSError:
            pass
        self._file = open(self._path, "w", encoding="utf-8", errors="replace")

    def write(self, text):
        with self._lock:
            if self._file is None:
                self._open()
            for part in text.splitlines(keepends=True):
                if self._fresh and part.strip():
                    self._file.write(time.strftime("%H:%M:%S  "))
                self._file.write(part)
                self._fresh = part.endswith("\n")
            self._file.flush()
        return len(text)

    def flush(self):
        pass

    def isatty(self):
        return False


def log_quietly(name):
    """A program without a console says its errors into a small file of its own."""
    if sys.stderr is None:
        sys.stdout = sys.stderr = Log(os.path.join(config.USER, name + ".log"))
