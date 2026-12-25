"""What the pretend games say while both of them run (see both.py).

The program is started there just as a player's is. This takes the place of one part of it only, for which GitHub's
computers have no loudspeakers: Windows handing over what one program plays. Python loads it before the program itself
(both.py writes a sitecustomize.py for that).
"""
import json
import os
import sys
import threading
import time

FOLDER, RATE = os.environ.get("PRETEND_SOUND", ""), 48000


def _note(what):
    with open(os.path.join(FOLDER, f"program {os.getpid()}.txt"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(what) + "\n")


def programs():
    """{process number: [its command line, the process numbers of the games it has listened to...]}"""
    out = {}
    for name in os.listdir(FOLDER):
        if name.startswith("program "):
            with open(os.path.join(FOLDER, name), encoding="utf-8") as fh:
                rows = fh.read().split("\n")[:-1]
            if rows:                                     # (it may just be about to write the first one)
                out[int(name[8:-4])] = [json.loads(row) for row in rows]
    return out


def say(pid, sound):
    """The game with this process number says this now (a file of samples, 48000 a second). -> the time it begins"""
    begins = time.time() + 0.05
    with open(os.path.join(FOLDER, f"said by {pid}.txt"), "a", encoding="utf-8") as fh:
        fh.write(f"{begins!r} {sound}\n")
    return begins


class Capture:
    """In place of gameaudio.GameCapture: what the game with this process number says, over a little noise."""
    rate = RATE

    def __init__(self, pid, push):
        self.pid, self.push, self.error, self.running, self.heard = pid, push, None, False, False
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="pretend sound")

    def start(self):
        _note(self.pid)
        self.thread.start()

    def stop(self):
        self._stop.set()
        if self.thread.is_alive():
            self.thread.join(timeout=2)
        self.running = False

    def _run(self):
        import numpy as np

        rng, said = np.random.default_rng(self.pid), []
        begun, count = time.time(), 0
        self.running = self.heard = True
        while not self._stop.wait(0.01):
            try:
                with open(os.path.join(FOLDER, f"said by {self.pid}.txt"), encoding="utf-8") as fh:
                    rows = fh.read().split("\n")[:-1]
            except OSError:                              # it hasn't said anything yet
                rows = []
            for row in rows[len(said):]:
                at, sound = row.split(" ", 1)
                said.append((round((float(at) - begun) * RATE), np.load(sound)))
            n = int((time.time() - begun) * RATE) - count
            if n <= 0:
                continue
            out = rng.standard_normal(n).astype(np.float32) * 0.004
            for first, x in said:
                a, b = max(0, first - count), min(n, first - count + len(x))
                if a < b:
                    out[a:b] += x[a + count - first:b + count - first]
            count += n
            self.push(out)


def install():
    _note(sys.orig_argv)
    if "--session" in sys.orig_argv:
        from absolutesubs import gameaudio

        gameaudio.GameCapture = Capture
