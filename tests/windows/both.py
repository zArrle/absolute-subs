"""Both games at once on a real Windows, with the icon beside the clock as a player has it: whichever game is in front has
its subtitles, without anything being started anew, nothing of the other one is shown, and no window of ours ever takes the
front from a game.

    python tests/windows/both.py GenshinImpact.exe pictures

The program runs just as it does for a player, all its parts as processes of their own; only what the pretend games say
comes from pretend_sound.py. Both have the same noises for voices, so that whoever listened to the wrong one would
find a line in it. Like play.py it only runs on throwaway computers.
"""
import ctypes
import glob
import itertools
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback

import play  # (first of all: it gives the program a folder of its own for its settings)

NOTES = os.environ["PRETEND_SOUND"] = os.path.join(play.TMP, "sound")

import fake_game  # noqa: E402
import numpy as np  # noqa: E402
import pretend_sound  # noqa: E402

from absolutesubs import config, startup, window, words  # noqa: E402
from absolutesubs.fonts import find_font  # noqa: E402
from absolutesubs.overlay import BASELINE, STRIP_TOP  # noqa: E402
from absolutesubs.starrail import LOOKS  # noqa: E402

# ...and somebody makes a speech, in both games: long enough to go away and come back in the middle of it
fake_game.TITLES += (("Speech", fake_game.FIELD | fake_game.LONG),)
SPEECH = 4.0                       # seconds

check, u = play.check, window._u
ALT, RELEASED, MINIMIZE, RESTORE, WM_COMMAND, QUIT = 0x12, 2, 6, 9, 0x111, 3
IN_TIME = 2.0                      # seconds after a line has begun its subtitle is there, at the latest
SAME = 12                          # pixels: so many may be different in a picture that is as it must be


def until(what, seconds):
    """What it gives as soon as that is something, or after so many seconds the last it gave."""
    end = time.monotonic() + seconds
    while True:
        found = what()
        if found or time.monotonic() > end:
            return found
        time.sleep(0.05)


def runs(pid):
    h = window._k.OpenProcess(0x00100000, False, pid)                # SYNCHRONIZE
    if not h:
        return False
    try:
        return window._k.WaitForSingleObject(h, 0) == 0x102          # WAIT_TIMEOUT: it hasn't ended
    finally:
        window._k.CloseHandle(h)


def in_front():
    """(whether the window being used is one of the program's, which one it is)"""
    hwnd, pid = u.GetForegroundWindow(), ctypes.c_ulong()
    title = ctypes.create_unicode_buffer(100)
    u.GetWindowTextW(hwnd, title, 100)
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    ours = pretend_sound.programs().get(pid.value)
    whose = " ".join(ours[0][-2:]) if ours else os.path.basename(window.program_of(pid.value) or "nobody")
    return bool(ours), f"'{title.value}' of {whose}"


def differ(a, b):
    """How many pixels of two pictures are clearly different."""
    return int((np.abs(a.astype(np.int16) - b).max(axis=2) > 40).sum())


class Game:
    """A pretend game that covers the whole screen."""

    def __init__(self, name, title, program, size):
        self.name, self.title, self.size, self.process = name, title, size, None
        self.exe, data, sounds = fake_game.main(os.path.join(play.TMP, title.replace(":", "")), program,
                                                os.path.join(config.USER, "texts", name), name)
        for i, x in enumerate(sounds):
            np.save(os.path.join(NOTES, f"{name} {i}.npy"), (x * 0.4).astype(np.float32))
        play.GAME = name
        play.Play.settings(self)                          # what the game would have written into the registry
        w, h = size
        self.look = LOOKS[name](config.load(name), find_font({}, self.exe, "RU"), w, h - self.top, self.k,
                                int(h - BASELINE * self.k + 0.5) - self.top)
        self.alone = self.picture()

    @property
    def k(self):
        return play.scale_of(*self.size)

    @property
    def top(self):
        return max(0, int(self.size[1] - STRIP_TOP * self.k))

    def picture(self, item=None):
        """The whole screen as it must be, with this subtitle or without any. (The colours are those of fake_game.c)"""
        w, h = self.size
        t = 255 * np.arange(h) // h
        sky, ground = (((24 + t // 4, 20 + t // 5, 60 + t // 3), (40 + t // 8, 44 + t // 8, 60 + t // 8))
                       if self.name == "starrail" else
                       ((70 + t // 2, 120 + t // 3, 200 + 0 * t), (60 + t // 8, 110 - t // 8, 70 + 0 * t)))
        rows = np.where((np.arange(h) * 3 > h * 2)[:, None], np.stack(ground, 1), np.stack(sky, 1))
        out = np.repeat(rows[:, None], w, axis=1).astype(np.uint8)
        if item:
            text = np.asarray(self.look.render([item]), dtype=np.float32)
            a, under = text[..., 3:] / 255, out[self.top:self.top + len(text)]
            under[...] = np.round(under * (1 - a) + text[..., :3] * a)
        return out

    def line(self, i):
        """The subtitle of a line."""
        who, title = ALL[i]
        return {"speaker": who, "text": f"{who}: «{title.lower()}». Это фраза номер {i}.", "battle": self.name == "starrail"}

    def start(self):
        self.process = subprocess.Popen([self.exe, "0", "0", *map(str, self.size), self.title])
        return bool(until(lambda: self.hwnd, 10)) and until(lambda: u.GetForegroundWindow() == self.hwnd, 5)

    @property
    def hwnd(self):
        return u.FindWindowW("UnityWndClass", self.title)

    def to_front(self):
        """As if the player had chosen its window. -> the time it came to the front, or None"""
        hwnd = self.hwnd
        for _ in range(100):
            if u.IsIconic(hwnd):
                u.ShowWindow(hwnd, RESTORE)
            u.keybd_event(ALT, 0, 0, 0)                   # (Windows lets a program to the front after a key was pressed)
            u.keybd_event(ALT, 0, RELEASED, 0)
            u.SetForegroundWindow(hwnd)
            for _ in range(50):
                if u.GetForegroundWindow() == hwnd:
                    return time.time()
                time.sleep(0.001)

    def say(self, i):
        return pretend_sound.say(self.process.pid, os.path.join(NOTES, f"{self.name} {i}.npy"))


ALL = [(who, title) for who in fake_game.PEOPLE for title, _ in fake_game.TITLES
       for _ in range(3 if title in ("Skill", "Burst") else 1)]
SHORT, LONG = ([i for i, (who, title) in enumerate(ALL) if who in ("Blue Heron", "Clay Badger") and title in titles]
               for titles in (("Skill", "Burst"), ("Speech",)))


class Both(play.Play):
    def __init__(self, program, pictures):
        self.pictures, self.count, self.came = pictures, 0, []
        self.size = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
        self.genshin = Game("genshin", "Genshin Impact", program, self.size)
        self.rail = Game("starrail", "Honkai: Star Rail", program, self.size)
        self.next, self.speeches = itertools.cycle(SHORT), itertools.cycle(LONG)

    def guard(self):
        """Notes every window of the program that comes to the front: it would take the keyboard from the game."""
        last = None
        while True:
            hwnd = u.GetForegroundWindow()
            if hwnd != last:
                last, (ours, which) = hwnd, in_front()
                if ours:
                    self.came.append(which)
            time.sleep(0.003)

    def screen(self):
        return window.grab(0, 0, *self.size)

    def picture(self, name):
        return super().picture(name.replace(":", ""))     # (Windows has no such names)

    def sessions(self):
        """{process number: the pretend games it listens to} of the sessions running now"""
        names = {g.process.pid: g.title for g in (self.genshin, self.rail) if g.process}
        return {pid: [names.get(x, x) for x in dict.fromkeys(heard)]
                for pid, (args, *heard) in pretend_sound.programs().items() if "--session" in args and runs(pid)}

    def appears(self, game, item, since, seconds):
        """How long after `since` the game was on the whole screen with this subtitle and with nothing else (None: never)"""
        ok = until(self.showing(game, item), since + seconds - time.time())
        return time.time() - since if ok else None

    def showing(self, game, item):
        """What tells whether that is what the screen looks like. (Two lines may differ by nothing but a figure)"""
        wanted = game.picture(item)

        def there():
            self.off = differ(self.screen(), wanted)
            return self.off <= SAME

        return there

    def plain(self, game, seconds=8.0):
        """Whether the game is on the whole screen and no subtitle, now or soon."""
        return until(lambda: differ(self.screen(), game.alone) <= SAME, seconds)

    def stays_plain(self, game, since, seconds):
        """(how long after `since` it was so, how many pixels were different at most from then on)"""
        came, most = None, 0
        while time.time() < since + seconds:
            now = time.time()
            off = differ(self.screen(), game.alone)
            if came is not None:
                most = max(most, off)
            elif off <= SAME:
                came = now - since
        return came, most

    def nothing_left(self, what, game, since, seconds=3.0):
        """This game has just come to the front: there is nothing on it, from the first moment on."""
        came, most = self.stays_plain(game, since, seconds) if since else (None, 0)
        self.picture(what)
        check(what, came is not None and came < 0.3 and most <= SAME,
              f"({came:.2f} s after it came to the front, then {most} pixels)" if came is not None else "(never)")

    def speaks(self, game, when, behind=None):
        """The game in front says a line (and at the same moment the one behind it another): it is on the screen in time."""
        i = next(self.next)
        since = game.say(i)
        if behind:
            behind.say(next(self.next))
        took = self.appears(game, game.line(i), since, IN_TIME)
        self.picture(f"{game.name}, {when}")
        check(f"{game.title} has its subtitle: {when}", took is not None,
              f"({took:.2f} s after the line began, {self.off} pixels are different)" if took else
              f"({self.off} pixels are different; in front: {in_front()[1]})")
        check(f"{game.title}: it goes again", self.plain(game))

    def greets(self, game):
        """The game has just come to the front, and its session says that it works."""
        took = self.appears(game, {"speaker": "", "text": words.of("RU")["in_game_on"]}, time.time(), 20)
        self.picture(f"{game.name}, the greeting")
        check(f"{game.title} is told that the subtitles are on", took is not None,
              f"(after {took:.1f} s)" if took else f"(in front: {in_front()[1]})")

    def says_nothing(self, front, behind, when):
        """The one behind says a line: nothing of it is seen."""
        behind.say(next(self.next))
        came, most = self.stays_plain(front, time.time(), 3.0)
        self.picture(f"{front.name}, {when}")
        check(f"{front.title} is in front, {behind.title} speaks: nothing is shown", came is not None and most <= SAME,
              f"({most} pixels)")

    def is_left(self, game, other):
        """The player goes to the other game while somebody speaks, and comes back when that is over; then once more, and
        comes back while they are still speaking."""
        name, i = game.title, next(self.next)
        since = game.say(i)
        check(f"{name} has its subtitle: somebody speaks", self.appears(game, game.line(i), since, IN_TIME) is not None)
        self.nothing_left(f"{name} is left in the middle of a line, it isn't over {other.title}", other, other.to_front())
        self.nothing_left(f"back in {name}, nothing is left of the line", game, game.to_front())

        i = next(self.speeches)
        there, since = self.showing(game, game.line(i)), game.say(i)
        check(f"{name} has its subtitle: somebody makes a speech", until(there, IN_TIME))
        time.sleep(max(0.0, since + 0.3 * SPEECH - time.time()))
        self.nothing_left(f"{name} is left in the middle of the speech", other, other.to_front(), 1.0)
        back = game.to_front()
        again = until(there, 1.5) and time.time() - back
        self.picture(f"{game.name}, the speech goes on")
        check(f"back in {name}, the speech goes on", bool(again), f"(shown again after {again:.2f} s)" if again else "")
        time.sleep(max(0.0, since + SPEECH - 0.4 - time.time()))
        check(f"{name}: it is there until the speech is over", there())
        gone = self.plain(game, since + SPEECH + 3.0 - time.time())
        check(f"{name}: and goes then", gone, f"({time.time() - since - SPEECH:.1f} s after its end)")

    # ---------- what happens ----------
    def scenes(self):
        genshin, rail = self.genshin, self.rail
        threading.Thread(target=self.guard, daemon=True).start()
        startup.start("--tray")
        self.icon = until(lambda: u.FindWindowW("AbsoluteSubsTray", None), 20)
        check("the icon is there", bool(self.icon))
        started = rail.start(), genshin.start()
        check("both games run, Genshin Impact is in front", all(started) and self.plain(genshin), started)
        self.greets(genshin)
        self.speaks(genshin, "the first game")

        check("Star Rail comes to the front", bool(rail.to_front()))
        self.greets(rail)
        self.speaks(rail, "the other game")
        two = self.sessions()
        check("a session for each game, and each hears only its own", sorted(two.values()) == [[genshin.title], [rail.title]],
              list(two.values()))
        self.says_nothing(rail, genshin, "Genshin speaks behind it")
        self.speaks(rail, "both speak", genshin)

        u.ShowWindow(rail.hwnd, MINIMIZE)                 # as a game that has the screen for itself does
        check("back to Genshin", bool(genshin.to_front()))
        self.speaks(genshin, "straight after coming back")
        self.says_nothing(genshin, rail, "Star Rail speaks behind it")
        self.speaks(genshin, "both speak", rail)
        rail.to_front()                                   # (its window is open again)
        genshin.to_front()
        time.sleep(1.0)
        self.is_left(genshin, rail)
        rail.to_front()
        self.is_left(rail, genshin)
        for game in (genshin, rail):                      # to and fro
            game.to_front()
            self.speaks(game, "to and fro")
        check("still the same two sessions", self.sessions() == two)

        genshin.process.kill()
        rail.to_front()
        self.speaks(rail, "Genshin was closed")
        left = until(lambda: len(self.sessions()) == 1 and self.sessions(), 15)
        check("only the session of the closed game ends", left == {p: x for p, x in two.items() if x == [rail.title]}, left)
        self.speaks(rail, "alone")
        check("Genshin is started again", genshin.start() and self.plain(genshin))
        self.greets(genshin)
        self.speaks(genshin, "started again")
        rail.to_front()
        self.speaks(rail, "after that")
        two = self.sessions()
        check("two sessions again, the older one is still the same", len(two) == 2 and set(left or ()) <= set(two),
              list(two.values()))

        u.PostMessageW(self.icon, WM_COMMAND, QUIT, 0)    # the one in the menu of the icon
        until(lambda: not self.ours(), 5)
        check("nothing of the program is left when the icon is told to quit", not self.ours(), self.ours())
        check("it never took the front from a game", not self.came, ", ".join(self.came))

    def ours(self):
        return [pid for pid in pretend_sound.programs() if runs(pid)]

    def logs(self):
        """What the program wrote."""
        text = ""
        for path in sorted(glob.glob(os.path.join(config.USER, "*.log"))):
            shutil.copy(path, self.pictures)
            with open(path, encoding="utf-8") as fh:
                this = fh.read()
            print(f"---------- {os.path.basename(path)}\n{this}")
            text += this
        check("it has no errors to report", "Traceback" not in text)

    def run(self):
        try:
            self.scenes()
        except Exception:
            play.wrong.append("the test itself")
            traceback.print_exc()
        finally:
            for game in (self.genshin, self.rail):
                if game.process:
                    game.process.kill()
            for pid in self.ours():
                os.kill(pid, 9)
            time.sleep(0.5)
            self.logs()


def main(program, pictures):
    from ctypes import c_int, c_size_t, c_uint
    from ctypes.wintypes import DWORD, HANDLE, HWND, LPCWSTR

    window.enable_dpi_awareness()
    u.GetSystemMetrics.argtypes = [c_int]
    u.FindWindowW.argtypes, u.FindWindowW.restype = [LPCWSTR, LPCWSTR], HWND
    u.SetForegroundWindow.argtypes, u.ShowWindow.argtypes = [HWND], [HWND, c_int]
    u.PostMessageW.argtypes = [HWND, c_uint, c_size_t, c_size_t]
    window._k.WaitForSingleObject.argtypes, window._k.WaitForSingleObject.restype = [HANDLE, DWORD], DWORD
    for folder in (pictures, NOTES):
        os.makedirs(folder, exist_ok=True)
    # Python looks for this file wherever it is started: in the program, too
    before = os.path.join(play.TMP, "python")
    os.makedirs(before)
    with open(os.path.join(before, "sitecustomize.py"), "w", encoding="utf-8") as fh:
        fh.write(f"import sys\nsys.path += {[play.HERE, config.PROGRAM]!r}\nimport pretend_sound\npretend_sound.install()\n")
    os.environ["PYTHONPATH"] = before
    Both(program, pictures).run()
    print(f"{len(play.done)} right, {len(play.wrong)} wrong{': ' if play.wrong else ''}{', '.join(play.wrong)}")
    return 1 if play.wrong else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
