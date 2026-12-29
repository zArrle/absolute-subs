"""The whole program on a real Windows, with a pretend game: its window, its folder, its settings in the registry.
Its made-up voices are fed in where the sound of the game would come from. Pictures of the screen go into the
folder given.

    python tests/windows/play.py GenshinImpact.exe pictures [starrail]

It writes into the registry where the real game keeps its settings, so it only runs on throwaway computers
(GitHub's, see .github/workflows/windows.yml).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", ".."), os.path.join(HERE, "..")]

if not os.environ.get("CI"):
    sys.exit("Only for throwaway computers: it changes the game's settings.")
TMP = tempfile.mkdtemp()
os.environ["LOCALAPPDATA"] = os.path.join(TMP, "user")
GAME = (sys.argv + ["genshin"])[3]

import fake_game  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from absolutesubs import audio, config, gamecheck, session, texts, window  # noqa: E402
from absolutesubs.overlay import parse_key, scale_of  # noqa: E402

RATE = 48000
done, wrong = [], []


def check(what, ok, more=""):
    (done if ok else wrong).append(what)
    print(f"{'ok    ' if ok else 'FAILED'}  {what} {more}", flush=True)


class Feeder:
    """In place of audio.SoundSource: plays the lines it is told to, over a little noise."""
    now = None

    def __init__(self, cfg, state, games=None):
        self.state, self.lock = state, threading.Lock()
        self.rng, self.queue, self.last = np.random.default_rng(1), np.zeros(0, np.float32), time.monotonic()
        self.last_audio_time = self.last
        Feeder.now = self

    def start(self):
        pass

    stop = start

    def say(self, x):
        with self.lock:
            self.queue = (x * 0.4).astype(np.float32)

    def wait(self, seconds):
        time.sleep(0.01)

    def read_raw(self):
        now = time.monotonic()
        n = int((now - self.last) * RATE)
        self.last += n / RATE
        self.last_audio_time = now
        out = self.rng.standard_normal(n).astype(np.float32) * 0.004
        with self.lock:
            k = min(n, len(self.queue))
            out[:k] += self.queue[:k]
            self.queue = self.queue[k:]
        return out, RATE


class Play:
    def __init__(self, program, pictures):
        self.pictures = pictures
        make = fake_game.star_rail if GAME == "starrail" else fake_game.genshin
        exe, self.data, self.sounds = make(os.path.join(TMP, "The game"))
        shutil.copy(program, exe)
        self.exe, self.other = exe, os.path.join(TMP, "Notes.exe")
        shutil.copy(program, self.other)
        self.shown, self.count, self.running = [], 0, []

    def settings(self):
        """What the game would have written."""
        import winreg

        where, name, value = {
            "genshin": (r"Software\miHoYo\Genshin Impact", "GENERAL_DATA_h2389025596",
                        b'{"deviceUUID":"","deviceLanguageType":8,"deviceVoiceLanguageType":2}\0'),
            "starrail": (r"Software\Cognosphere\Star Rail", "LanguageSettings_LocalTextLanguage_h2764291023", b"ru\0")}[GAME]
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, where, 0, winreg.KEY_WRITE) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_BINARY, value)
        config.save(in_recordings=True, update_texts=False)

    def picture(self, name, rect=None):
        w, h = window._u.GetSystemMetrics(0), window._u.GetSystemMetrics(1)
        a = window.grab(0, 0, w, h)
        self.count += 1
        Image.fromarray(a).save(os.path.join(self.pictures, f"{self.count:02d} {name}.png"))
        return a if rect is None else a[rect[1]:rect[1] + rect[3], rect[0]:rect[0] + rect[2]]

    def start(self, exe, rect, *title):
        return subprocess.Popen([exe, *map(str, rect), *title])

    def line(self, i, name, rect, wait=1.0):
        """Plays a line, and gives (what is on the screen while it is being said, what was there before)."""
        before = self.picture(f"{name}, before", rect).astype(int)
        Feeder.now.say(self.sounds[i])
        time.sleep(wait)
        return self.picture(name, rect).astype(int), before

    def subtitle(self, now, before):
        """(share of the picture changed, where: its middle, from 0 to 1 in both directions)"""
        ys, xs = np.nonzero(np.abs(now - before).max(axis=2) > 40)
        if len(ys) < 50:
            return 0.0, (0.0, 0.0)
        return len(ys) / now[..., 0].size, ((xs.min() + xs.max()) / 2 / now.shape[1], np.median(ys) / now.shape[0])

    def page(self, hwnd, rect, is_open=True):
        """Star Rail's page of a team in the pretend game, or its usual picture again."""
        if not is_open:
            window._u.InvalidateRect(hwnd, None, False)
            return
        w, h = rect[2:]
        k, a = scale_of(w, h), np.full((h, w, 3), 60, np.uint8)
        a[h - round(110 * k):] = 215
        a[round(46 * k):round(90 * k), round(50 * k):round(88 * k)] = 230, 190, 110        # the golden sign
        sign = Image.fromarray(gamecheck._way_out()[0].astype(np.uint8))              # (made for a game 540 pixels high)
        sign = np.asarray(sign.resize((round(48 * k),) * 2, Image.LANCZOS))
        y, x = round(66.3 * k) - len(sign) // 2, w - round(57.7 * k) - len(sign) // 2
        part = a[y:y + len(sign), x:x + len(sign)]
        np.maximum(part, sign[..., None], out=part)
        p = window.Picture(w, h)
        p.pixels[..., :3] = a[..., ::-1]
        dc = window._u.GetDC(hwnd)
        window._g.BitBlt(dc, 0, 0, w, h, p.dc, 0, 0, 0x00CC0020)
        window._g.GdiFlush()
        window._u.ReleaseDC(hwnd, dc)
        p.close()

    def in_place(self, what, now, before, battle=True, least=100, most=260):
        share, (x, y) = self.subtitle(now, before)
        h, w = now.shape[:2]
        up = (1 - y) * h / scale_of(w, h)             # as many pixels above the bottom in a game 1080 pixels high
        if battle and GAME == "starrail":
            least, most = 320, 400
        check(what, 0.001 < share < 0.15 and abs(x - 0.5) < 0.02 and least < up < most,
              f"({share * 100:.2f} % of the picture, middle at {x:.3f}, {up:.0f} px from the bottom)")

    def press(self, held=0.06):
        mods, key = parse_key(config.DEFAULTS["off_key"])
        all_of_them = [k for m, k in ((1, 0x12), (2, 0x11), (4, 0x10)) if mods & m] + [key]
        for k in all_of_them:
            window._u.keybd_event(k, 0, 0, 0)
        time.sleep(held)
        for k in reversed(all_of_them):
            window._u.keybd_event(k, 0, 2, 0)
        time.sleep(0.5)

    def keys(self):
        """The key that hides the subtitles."""
        off = []
        for held in (0.06, 0.06, 0.8, 0.02):
            self.press(held)
            off.append(self.overlay.off)
        check("the key hides the subtitles and brings them back, once for each press", off == [True, False, True, False], str(off))
        time.sleep(1.5)

    # ---------- what happens ----------
    def direct(self):
        try:
            self.scenes()
        except Exception:
            wrong.append("the test itself")
            traceback.print_exc()
        finally:
            for p in self.running:
                p.kill()

    def scenes(self):
        first = (40, 30, 960, 540)
        game = self.start(self.exe, first)
        self.running = [game]
        for _ in range(200):
            time.sleep(0.1)
            if Feeder.now and Feeder.now.state.get("game_pid"):
                break
        check("the game is found in front", Feeder.now.state.get("game_pid") == game.pid and Feeder.now.state["game_active"])
        time.sleep(1.5)
        self.picture("the greeting", first)
        time.sleep(6.0)                               # everybody's lines are learned meanwhile
        who = {n: i for i, n in enumerate(fake_game.PEOPLE)}
        rows, _ = fake_game.lines(lambda who, t, k: "")
        said = [i for i, r in enumerate(rows) if r[1] == who["Blue Heron"] and r[3] in ("Skill", "Burst")]
        chat = next(i for i, r in enumerate(rows) if r[1] == who["Blue Heron"] and r[3] == "Chat")
        hwnd = window._u.GetForegroundWindow()
        if GAME == "starrail":
            fallen = next(i for i, r in enumerate(rows) if r[1] == who["Blue Heron"] and r[3] == "Fallen")
            now, before = self.line(fallen, "in the world", first, 0.9)
            self.in_place("in the world it is lower than in a battle", now, before, battle=False, least=200, most=300)
            time.sleep(4.0)
            self.page(hwnd, first)
            time.sleep(0.5)
            now, before = self.line(chat, "a team is put together", first, 1.5)
            self.in_place("where a team is put together it is above it", now, before, battle=False, least=930, most=955)
            self.page(hwnd, first, False)
            time.sleep(0.5)
            now, before = self.picture("the page is closed", first).astype(int), None
            time.sleep(6.0)
            after = self.picture("nobody speaks", first).astype(int)
            check("it goes with the page", self.subtitle(now, after)[0] == 0.0)
            self.page(hwnd, first)
            time.sleep(0.5)
            now, before = self.line(said[1], "a menu during a battle", first, 0.8)
            check("a battle isn't heard over a menu", self.subtitle(now, before)[0] == 0.0)
            self.page(hwnd, first, False)
        else:
            now, before = self.line(chat, "a long line", first, 2.2)
            self.in_place("a line is shown while it is being said", now, before, battle=False)
        time.sleep(6.0)
        now, before = self.line(said[0], "a skill", first, 0.8)
        self.in_place("a short line of the same character", now, before)
        time.sleep(3.5)

        # the window is moved and gets another size
        second = (0, 0, window._u.GetSystemMetrics(0), window._u.GetSystemMetrics(1))
        window._u.SetWindowPos(hwnd, None, *second, 0x0014)
        time.sleep(1.5)
        now, before = self.line(said[1], "the whole screen", second, 0.8)
        self.in_place("the subtitles follow the game's size", now, before)
        time.sleep(3.5)

        # settings changed while playing
        config.save(text_scale=1.6, text_language="EN", in_recordings=False)
        time.sleep(2.5)
        now, before = self.line(said[2], "hidden from recordings", second, 0.8)
        check("left out of recordings if the user wants that", self.subtitle(now, before)[0] == 0.0 and self.overlay.alpha > 0)
        config.save(in_recordings=True)
        time.sleep(3.5)
        now, before = self.line(said[3], "larger and in English", second, 0.8)
        self.in_place("a new size and language", now, before)
        time.sleep(3.5)

        self.keys()

        # another program in front
        notes = self.start(self.other, (100, 100, 700, 400), "Notes")
        self.running.append(notes)
        time.sleep(1.5)
        check("another program is in front", not Feeder.now.state["game_active"])
        now, before = self.line(said[4], "another program", second, 0.8)
        check("nothing is shown over other programs", self.subtitle(now, before)[0] == 0.0)
        self.press()
        check("the key does nothing there", not self.overlay.off)
        notes.kill()
        time.sleep(3.0)
        game.kill()
        self.closed = time.monotonic()

    def run(self):
        self.settings()
        me = self

        class Overlay(session_overlay()):
            def __init__(self, *args):
                super().__init__(*args)
                me.overlay = self

            def _receive(self, sub, now):
                if sub.get("text") and not sub.get("status"):
                    me.shown.append(sub["text"])
                return super()._receive(sub, now)

        t = threading.Thread(target=self.direct, daemon=True)
        t.start()
        self.closed = float("nan")
        ok = session.run(gone=3.0, wait=60.0, overlay_class=Overlay)
        for p in self.running:                        # (nothing stays for the next test)
            p.kill()
        after = time.monotonic() - self.closed
        check("it ends with the game", ok and 1.0 < after < 10.0, f"({after:.1f} s after it)")
        check("the texts are in the game's language, then in the one chosen",
              any("Это фраза" in x for x in self.shown) and any("This is line" in x for x in self.shown))
        print(*self.shown, sep="\n")


def session_overlay():
    from absolutesubs.overlay import Overlay

    return Overlay


def main(program, pictures):
    from ctypes import c_int, c_uint, c_void_p

    from ctypes.wintypes import HWND

    window.enable_dpi_awareness()
    window._u.GetSystemMetrics.argtypes = [c_int]
    window._u.InvalidateRect.argtypes = [HWND, c_void_p, c_int]
    window._u.SetWindowPos.argtypes = [HWND, HWND, c_int, c_int, c_int, c_int, c_uint]
    os.makedirs(pictures, exist_ok=True)
    play = Play(program, pictures)
    texts.folder = lambda game, language="EN": play.data
    audio.SoundSource = Feeder
    play.run()
    print(f"{len(done)} right, {len(wrong)} wrong{': ' if wrong else ''}{', '.join(wrong)}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
