"""Absolute Subs --check: does everything the program needs work on this computer?

Shows a sample subtitle for a moment, and writes check.txt and two pictures into the program's folder
(%LOCALAPPDATA%\\Absolute Subs). The pictures show only this program's own windows, so they can go with a bug report.
"""
import os
import platform
import queue
import sys
import time
import traceback

from . import __version__, config

TESTS = []


def test(f):
    TESTS.append(f)
    return f


@test
def voice_library():
    import random

    import numpy as np

    from .native import SR, Bank, flat, voice

    noise = np.frombuffer(random.Random(0).randbytes(2 * 96000), dtype="<i2").astype(np.float32)
    x = np.clip(np.convolve(noise, np.hanning(24) / 12, "same"), -32000, 32000).astype("<i2")
    head = b"RIFF" + (36 + 2 * len(x)).to_bytes(4, "little") + b"WAVEfmt " + bytes(
        (16, 0, 0, 0, 1, 0, 1, 0)) + (48000).to_bytes(4, "little") + (96000).to_bytes(4, "little") + bytes((2, 0, 16, 0))
    a, n = voice(head + b"data" + (2 * len(x)).to_bytes(4, "little") + x.tobytes())
    bank = Bank(4096, 1600, 1)
    bank.put(0, flat(a, True)[:4096])
    hits = bank.search(flat(a[800:2400]), 0.3)
    assert n == SR * 2 and hits and hits[0][1] == 800, f"{n} samples, {hits[:3]}"
    return "reads and finds"


@test
def the_texts():
    from . import texts
    from .voices import GAMES
    from .window import GAMES as PROGRAMS
    from .words import LANGUAGES

    out = []
    for game in dict.fromkeys(GAMES[p.lower()][0] for p in PROGRAMS):
        folder = texts.folder(game)
        have = [x for x in LANGUAGES if os.path.exists(os.path.join(folder, f"{x}.json.gz"))]
        assert "EN" in have, f"no texts in {folder}"
        out.append(f"{game}: {len(have)} languages, {folder}")
    return "; ".join(out)


@test
def the_window():
    """A subtitle is really on the screen, over a picture that stands for the game."""
    import tkinter as tk

    import numpy as np
    from PIL import Image, ImageTk

    from .fonts import find_font
    from .overlay import Overlay
    from .settings import scene
    from .window import enable_dpi_awareness, grab

    enable_dpi_awareness()
    cfg = dict(config.DEFAULTS, in_recordings=True, avoid_game_subtitles=False)

    class Watch:
        rect = None

        def look(self):
            return (0, self.rect) if self.rect else None

        def closed(self):
            return False

    watch, inbox = Watch(), queue.Queue()
    o = Overlay(cfg, inbox, find_font(cfg, None), {"game_active": True}, watch)
    w, h = o.root.winfo_screenwidth(), o.root.winfo_screenheight()
    watch.rect = x, y, rw, rh = w // 8, h // 8, w * 3 // 4, h * 3 // 4
    game = tk.Toplevel(o.root, bd=0)                                  # nothing of the user's gets into the picture
    game.overrideredirect(True)
    game.attributes("-topmost", True)
    game.geometry(f"{rw}x{rh}+{x}+{y}")
    picture = ImageTk.PhotoImage(scene(rw, rh), master=o.root)
    tk.Label(game, image=picture, bd=0).pack()
    pictures = {}

    def shoot(name):
        pictures[name] = grab(x, y, rw, rh)

    o.root.after(300, o._keep_on_top)                                 # the subtitles over it
    o.root.after(900, lambda: shoot("before"))
    o.root.after(1000, lambda: inbox.put({"speaker": "Absolute Subs", "text": "This is a test. It goes away by itself."}))
    o.root.after(2400, lambda: shoot("with"))
    o.root.after(2500, o.stop)
    o.run()
    Image.fromarray(pictures["with"]).save(os.path.join(config.USER, "check.png"))
    changed = np.abs(pictures["with"].astype(int) - pictures["before"]).max(axis=2) > 40
    ys, xs = np.nonzero(changed)
    assert len(ys) > 500, "the subtitle isn't on the screen"
    assert np.median(ys) > rh * 0.6 and changed.mean() < 0.2, "the subtitle isn't where it belongs"
    return f"{w} x {h}, the subtitle covers {changed.mean() * 100:.1f} % of the picture"


@test
def the_settings():
    from PIL import Image

    from .settings import Window
    from .window import grab

    w = Window()
    r, size = w.root, []

    def shoot():
        r.lift()
        r.update()
        size[:] = r.winfo_width(), r.winfo_height()
        Image.fromarray(grab(r.winfo_rootx(), r.winfo_rooty(), *size)).save(os.path.join(config.USER, "check-settings.png"))
        r.destroy()

    r.attributes("-topmost", True)
    r.after(700, shoot)
    r.mainloop()
    return f"{size[0]} x {size[1]}, {w.f * 100:.0f} %"


@test
def the_sound():
    """Windows gives the sound of one program (here of this one, which is silent)."""
    from .gameaudio import GameCapture

    got = []
    c = GameCapture(os.getpid(), got.append)
    c.start()
    time.sleep(1.5)
    running, error = c.running, c.error
    c.stop()
    if error or not running:
        from .audio import LoopbackCapture

        try:
            all_of_it = LoopbackCapture()
            all_of_it.start()
            time.sleep(0.3)
            all_of_it.stop()
            return f"only everything at once ({error or 'no answer'})"
        except Exception as e:
            return f"none on this computer ({error or 'no answer'}; {e})"
    return "of a single program"


@test
def the_icon():
    from .tray import Tray

    t = Tray()
    shown = t.icon is not None
    t.u.DestroyWindow(t.hwnd)
    return "beside the clock" if shown else "no picture"


@test
def the_game():
    from .gameaudio import find_process
    from .window import GAMES, program_of

    me = find_process([os.path.basename(sys.executable)])
    assert me and program_of(me), "Windows doesn't tell which programs are running"
    pid = find_process(GAMES)
    return f"running: {program_of(pid)}" if pid else "not running"


@test
def the_voices():
    """The voice files of the games that are installed here, and the languages set in them."""
    from . import texts
    from .fonts import find_font
    from .native import SR, voice
    from .voices import GAMES
    from .window import GAMES as PROGRAMS
    from .window import installed

    out = []
    for program in PROGRAMS:
        exe = installed(program)
        if exe is None:
            continue
        game, kind = GAMES[program.lower()]
        text, t0 = kind.chosen_text(), time.monotonic()
        v = kind(exe, texts.folder(game, text or "EN"), text or "EN")
        seconds, (_, length) = time.monotonic() - t0, voice(v.read(v.in_order()[0]))
        out.append(f"{exe}: {len(v)} of {len(v.lines)} lines, {v.language} (set in the game: {v.chosen_language()}); "
                   f"texts in {v.text_language} (set in the game: {text}); read in {seconds:.1f} s; the first is "
                   f"{length / SR:.1f} s long; font {find_font({}, exe, v.text_language)}")
        v.close()
    return "\n        ".join(out) or "no game found on this computer"


def main():
    os.makedirs(config.USER, exist_ok=True)
    rows = [f"Absolute Subs {__version__}, {platform.platform()}, Python {platform.python_version()}"]
    failed = 0
    for f in TESTS:
        name = f.__name__.replace("_", " ")
        try:
            rows.append(f"ok      {name}: {f()}")
        except Exception:
            failed += 1
            rows.append(f"FAILED  {name}\n{traceback.format_exc()}")
    text = "\n".join(rows) + "\n"
    with open(os.path.join(config.USER, "check.txt"), "w", encoding="utf-8") as fh:
        fh.write(text)
    if sys.stdout:
        print(text)
    return 1 if failed else 0
