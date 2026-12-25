"""One game being played: finds the lines in its sound and shows their subtitles, until the game is closed."""
import json
import os
import queue
import sys
import threading
import time
import traceback

from . import __version__, config, texts, words
from .fonts import find_font
from .gameaudio import find_process
from .voices import GAMES
from .window import GAMES as PROGRAMS
from .window import enable_dpi_awareness, installed, program_of


class Log:
    """Where print() goes when there is no console window: a file, with the time before every line."""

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


class GameFollower:
    """Tells when the game is over."""

    def __init__(self, find, now, gone=6.0, never_came=15 * 60.0):
        self._find, self.seen, self._last = find, False, now
        self.gone, self.never_came = gone, never_came       # seconds

    def over(self, now):
        if self._find():
            self.seen, self._last = True, now
            return False
        return now - self._last > (self.gone if self.seen else self.never_came)


def only_one(name="AbsoluteSubsIsRunning"):
    """False if another one is already running: two of them for one game would draw every subtitle twice."""
    if sys.platform != "win32":
        return True
    import ctypes
    from ctypes import wintypes as wt

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.argtypes, k.CreateMutexW.restype = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR], wt.HANDLE
    handle = k.CreateMutexW(None, False, name)
    only_one.handles.append(handle)                                       # kept until we exit
    return bool(handle) and ctypes.get_last_error() != 183                # ERROR_ALREADY_EXISTS


only_one.handles = []


class Ear:
    """Listens to the game and finds the lines by its own voice files (see finder.py)."""

    def __init__(self, cfg, exe, emit, state):
        from .audio import SoundSource
        from .finder import Finder

        game, kind = GAMES[os.path.basename(exe).lower()]
        self.cfg, self.kind = cfg, kind
        self.text = cfg["text_language"] or kind.chosen_text() or "EN"
        if cfg["update_texts"]:
            texts.refresh(game, self.text)
        learned = os.path.join(config.USER, "learned")
        voices = kind(exe, texts.folder(game, self.text), self.text, cfg["voice_language"] or None,
                      os.path.join(learned, f"places-{game}.json"))
        if len(voices) * 10 < len(voices.lines):
            raise FileNotFoundError(f"only {len(voices)} of {len(voices.lines)} voice lines found in {voices.data}")
        print(f"The game's own voice lines: {len(voices)} of {len(voices.lines)}, {voices.language}; "
              f"texts of version {voices.version} in {voices.text_language}")
        self.finder = Finder(voices, emit, cfg, state, os.path.join(learned, f"party-{game}.json"))
        print(f"In the party last time: {', '.join(voices.names[w] for w in self.finder.party) or 'not known yet'}")
        minutes = float(cfg.get("keep_sound_minutes") or 0)
        self.kept = SoundKeeper(os.path.join(learned, f"last-sound-{game}.wav"), minutes) if minutes else None
        self.source = SoundSource(cfg, state, games=[os.path.basename(exe)])
        self.source.start()
        self.down, self.fed, self.silent = None, time.monotonic(), False

    def ready(self):
        """Whether all the lines are known by now."""
        return self.finder.ready.is_set()

    def new_language(self):
        """The language of the texts, chosen in our settings or in the game's, has changed: they come in it from now on."""
        text = self.cfg["text_language"] or self.kind.chosen_text() or self.text
        if text == self.text:
            return False
        self.text = text
        self.finder.voices.set_text(text)
        print(f"   (texts in {self.finder.voices.text_language} from now on)")
        return True

    def listen(self):
        import numpy as np

        from .native import SR, Down

        raw, rate = self.source.read_raw()
        now = time.monotonic()
        if len(raw):
            if self.down is None or self.down.rate != rate:
                self.down = Down(rate)
            sound, at = self.down(raw), self.source.last_audio_time
            before = int((now - self.fed - len(raw) / rate) * SR) if self.silent else 0
            if before > 0:
                sound = np.concatenate([np.zeros(before, dtype=np.float32), sound])
            self.silent = False
        elif now - self.fed > 0.25:         # a silent game sends nothing at all: that is silence too
            sound, at, self.silent = np.zeros(int((now - self.fed) * SR), dtype=np.float32), now, True
        else:
            return
        self.fed = now
        if self.kept:
            self.kept.add(sound)
        self.finder.hear(sound, at)

    def close(self):
        self.source.stop()
        self.finder.close()
        if self.kept:
            self.kept.save()


class SoundKeeper:
    """The game's last minutes of sound (only the game's), to find out why a line was missed."""

    def __init__(self, path, minutes):
        from collections import deque

        self.path, self.most, self.count = path, int(minutes * 60 * 8000), 0
        self.parts, self.saved = deque(), time.monotonic()

    def add(self, sound):
        import numpy as np

        self.parts.append((np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes())
        self.count += len(sound)
        while self.count > self.most:
            self.count -= len(self.parts.popleft()) // 2
        if time.monotonic() - self.saved > 300:
            self.save()

    def save(self):
        import wave

        self.saved = time.monotonic()
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with wave.open(self.path, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(8000)
                w.writeframes(b"".join(self.parts))
            print(f"   (the game's last {self.count / 8000 / 60:.1f} min of sound kept in {self.path})")
        except OSError as e:
            print(f"   (couldn't keep the sound: {e})")


def listener(cfg, exe, out_q, stop, state, wake=lambda: None):
    """wake: called when there is something new in out_q"""
    def emit(subs):
        for sub in subs or ():
            out_q.put(sub)
        if subs:
            wake()
        for sub in subs or ():
            if cfg["print_debug"] and sub.get("text") and sub.get("debug"):
                who = f"{sub['speaker']}: " if sub["speaker"] else ""
                print(f"{sub['debug']}\n   -> {who}{sub['text']}")

    ear = Ear(cfg, exe, emit, state)
    state["text"] = ear.text
    ready, greet, settings, looked, errors = False, True, state.get("settings", 0), time.monotonic(), 0
    try:
        while not stop.is_set():
            if not ready and ear.ready():
                ready = True
                print("Ready. Voice lines will be subtitled.\n")
            if greet and ready and state.get("game_pid") and state.get("game_active"):
                greet = False                 # said once, in the game: from now on they work
                out_q.put({"speaker": "", "text": words.of(ear.text)["in_game_on"]})
            if state.get("settings", 0) != settings or time.monotonic() - looked > 3:   # (it can be changed in the game, too)
                settings, looked = state.get("settings", 0), time.monotonic()
                if ear.new_language():
                    state["text"], state["font"] = ear.text, find_font(cfg, exe, ear.text)
            try:
                ear.listen()
            except Exception:
                errors += 1
                traceback.print_exc()
                if errors >= 20:
                    raise
                time.sleep(0.5)
            if state.get("game_active", True):
                ear.source.wait(0.04)
            else:
                time.sleep(0.1)
    finally:
        ear.close()


def remember(exe):
    """The games played last, newest first: the settings window shows its sample in their font."""
    path = os.path.join(config.USER, "learned", "games.json")
    try:
        with open(path, encoding="utf-8") as fh:
            games = json.load(fh)
    except (OSError, ValueError):
        games = []
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(([exe] + [g for g in games if g != exe])[:4], fh, ensure_ascii=False)
    except OSError:
        pass


def run(gone=6.0, wait=15 * 60.0, watch=None, overlay_class=None, programs=PROGRAMS):
    """Wait for a game, then subtitle it until it is closed. False if it ended because of an error.
    programs: for these games only."""
    from .overlay import Overlay
    from .window import GameWatch

    cfg = config.load()
    print(f"Absolute Subs {__version__}")
    enable_dpi_awareness()
    follower = GameFollower(lambda: find_process(programs), time.monotonic(), gone, wait)
    exe = None
    while exe is None:
        pid = find_process(programs)
        exe = program_of(pid) or installed(next((p for p in programs if find_process([p])), "")) if pid else None
        if exe is None:
            if follower.over(time.monotonic()):
                print("Windows doesn't tell where the game is." if follower.seen else "The game never started.")
                return not follower.seen
            time.sleep(1.0)
    print(f"The game: {exe}")
    if not only_one("AbsoluteSubs " + os.path.basename(exe).lower()):
        print("Absolute Subs is already running for it.")
        return True
    if os.path.basename(exe).lower() not in GAMES:
        print("This game isn't known.")
        return False
    game, kind = GAMES[os.path.basename(exe).lower()]
    remember(exe)
    cfg = config.load(game)
    follower._find = lambda: find_process([os.path.basename(exe)])       # from now on only this one counts
    watch = watch or (GameWatch([os.path.basename(exe)]) if sys.platform == "win32" else None)
    font = find_font(cfg, exe, cfg["text_language"] or kind.chosen_text() or "EN")
    print(f"Subtitle font: {font or 'default'}")
    inbox, stop, failed = queue.Queue(), threading.Event(), threading.Event()
    state = {"game_active": True}
    overlay = (overlay_class or Overlay)(cfg, inbox, font, state, watch, game)

    def listen():
        try:
            listener(cfg, exe, inbox, stop, state, getattr(overlay, "wake", lambda: None))
        except Exception:
            traceback.print_exc()
            print("\nThe subtitles stopped because of the error above.")
            failed.set()
            overlay.stop()

    def follow():
        overlay.root.after(1500, follow)       # first: an error below must not end the watch
        if follower.over(time.monotonic()):
            print("The game has closed.")
            overlay.stop()

    overlay.root.after(1500, follow)
    t = threading.Thread(target=listen, daemon=True)
    t.start()
    try:
        overlay.run()
    except KeyboardInterrupt:
        pass
    stop.set()
    t.join(timeout=5)
    return not failed.is_set()


def tell(text):
    """A message box, for when there is no other window to read."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, "Absolute Subs", 0x30 | 0x10000)   # warning, to the front


def main(with_console=False, gone=6.0, quiet=False, program=None):
    """quiet: whoever started this one tells the user about an error. program: the game this one is for."""
    programs = [p for p in PROGRAMS if p.lower() == (program or "").lower()]
    if not programs and not only_one():
        print("Absolute Subs is already running.")
        return 0
    log = config.log_of(GAMES[programs[0].lower()][0] if programs else None)
    if not with_console:
        sys.stdout = sys.stderr = Log(log)
        print(time.strftime("%d.%m.%Y"))
    try:
        ok = run(gone, wait=float("inf") if with_console else 15 * 60.0, programs=programs or PROGRAMS)
    except Exception:
        traceback.print_exc()
        ok = False
    if not ok and not quiet and not with_console:
        tell(f"{words.of_windows()['failed']}\n\n{log}")
    return 0 if ok else 1
