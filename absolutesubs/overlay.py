"""The subtitles over the game: a see-through window that clicks go through (Windows)."""
import ctypes
import os
import queue
import sys
import threading
import time
import tkinter as tk

import numpy as np

from . import config, words
from .gamecheck import CHECKS, PAGES, Icons, is_bright, is_fight
from .starrail import LOOKS
from .window import GameWatch, Picture, above_us, grab, pointer_shown

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
HWND_TOPMOST = -1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
WDA_EXCLUDEFROMCAPTURE = 0x11            # Windows 10 2004 and later

# Where the games draw their subtitles, in pixels from the bottom of a picture 1080 pixels high
BASELINE = 176                           # the middle of the text's baselines
STRIP_TOP = 648                          # our window covers the picture from here down
LIFT = 130                               # how much higher ours go when the game has text of its own there
LOOKED_AT = (980, 380), (640, 100)       # the parts of it that are looked at all the time: their text, a corner (at most)


class BehindTheGame:
    """While our window is made it mustn't come to the front. Tk makes the first window of a program the active one, and that
    would take the keyboard from the game, and the game would seem to be left: no subtitles until it is chosen again. So
    Windows is told that nobody may come to the front now. That counts for every program until one of them takes it back:
    two sessions that start together have to wait for each other. And if ours has come there all the same (pressing Alt
    allows it again), the game gets its place back."""

    def __enter__(self):
        if sys.platform == "win32":
            from ctypes import wintypes as wt

            u, k = self.u, self.k = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
            u.GetForegroundWindow.restype, u.SetForegroundWindow.argtypes = wt.HWND, [wt.HWND]
            u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
            k.CreateMutexW.argtypes, k.CreateMutexW.restype = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR], wt.HANDLE
            k.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
            k.ReleaseMutex.argtypes = k.CloseHandle.argtypes = [wt.HANDLE]
            self.turn = k.CreateMutexW(None, False, "AbsoluteSubsMakesItsWindow")
            k.WaitForSingleObject(self.turn, 5000)
            self.before, self.number = u.GetForegroundWindow(), wt.DWORD
            u.LockSetForegroundWindow(1)

    def __exit__(self, *error):
        if sys.platform == "win32":
            self.u.LockSetForegroundWindow(2)
            front, whose = self.u.GetForegroundWindow(), self.number(os.getpid())
            if front:
                self.u.GetWindowThreadProcessId(front, ctypes.byref(whose))
            if self.before and front != self.before and whose.value == os.getpid():      # (or nobody's)
                self.u.SetForegroundWindow(self.before)
            self.k.ReleaseMutex(self.turn)
            self.k.CloseHandle(self.turn)


def scale_of(w, h):
    """The games draw their interface for 1920 x 1080 and fit it into whatever the picture is."""
    return min(w / 1920.0, h / 1080.0)


def premultiplied(image):
    """A picture the way Windows wants it: blue, green, red, each already dimmed by the opacity."""
    out = np.zeros((image.height, image.width, 4), dtype=np.uint8)
    box = image.getchannel("A").getbbox()
    if box:
        a, part = np.asarray(image.crop(box), dtype=np.uint16), out[box[1]:box[3], box[0]:box[2]]
        for channel, source in enumerate((2, 1, 0)):
            part[..., channel] = a[..., source] * a[..., 3] // 255
        part[..., 3] = a[..., 3]
    return out


class Turn:
    """From one picture to the next: what is in both (the name, the line) stays as it is, the old text goes and
    the new one comes."""

    def __init__(self, old, new, seconds, now):
        self.begins, self.seconds = now, max(0.001, seconds)
        other = old.view(np.uint32)[..., 0] != new.view(np.uint32)[..., 0]
        ys, xs = np.flatnonzero(other.any(axis=1)), np.flatnonzero(other.any(axis=0))
        self.part = (slice(ys[0], ys[-1] + 1), slice(xs[0], xs[-1] + 1)) if len(ys) else (slice(0, 0), slice(0, 0))
        self.last, same = new[self.part].copy(), ~other[self.part]
        self.old, self.new = old[self.part].astype(np.float32), new[self.part].astype(np.float32)
        self.old[same] = self.new[same] = 0
        self.same = self.last * same[..., None]

    def at(self, now):
        """(how that part looks now, is it over)"""
        t = (now - self.begins) / self.seconds
        if t >= 1.0:
            return self.last, True
        gone, come = max(0.0, 1.0 - t / 0.6), max(0.0, (t - 0.3) / 0.7)
        mixed = self.old * gone
        mixed += self.new * come
        return mixed.astype(np.uint8) + self.same, False


class _Layer:
    """The window's picture, with its own transparency for every pixel. The window is only as large as what there is to
    see: Windows mixes all of it into every picture of the game. While there is nothing it is a single clear pixel."""

    def __init__(self, hwnd, x, y):
        from ctypes import wintypes as wt

        class BLENDFUNCTION(ctypes.Structure):
            _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("alpha", ctypes.c_ubyte),
                        ("format", ctypes.c_ubyte)]

        self.wt, self.blend_function = wt, BLENDFUNCTION
        self.hwnd, self.x, self.y = hwnd, x, y            # the corner of the strip it may be in
        self.box = 0, 0, 1, 1                             # where it is in there (left, top, right, bottom)
        self.picture, self.turn, self.told = Picture(1, 1), None, None
        self.update = ctypes.WinDLL("user32").UpdateLayeredWindow
        self.update.argtypes = [wt.HWND, wt.HDC, ctypes.c_void_p, ctypes.c_void_p, wt.HDC, ctypes.c_void_p, wt.DWORD,
                                ctypes.c_void_p, wt.DWORD]
        self.update.restype = wt.BOOL
        self.push(None, 0)

    def push(self, drawn, alpha=255, smoothly=0.0):
        """Show this picture (see Renderer.draw; None: nothing at all): at once, or within so many seconds."""
        new, (x, y) = (premultiplied(drawn[0]), drawn[1]) if drawn else (np.zeros((1, 1, 4), np.uint8), self.box[:2])
        box, before = (x, y, x + new.shape[1], y + new.shape[0]), self.box
        if smoothly:                                      # both of them are to be seen: it grows if need be
            box = *map(min, box[:2], before[:2]), *map(max, box[2:], before[2:])
        whole = np.zeros((box[3] - box[1], box[2] - box[0], 4), np.uint8)
        if box != before:
            old, self.picture, self.box = self.picture, Picture(whole.shape[1], whole.shape[0]), box
            self.picture.pixels[...] = 0
            if smoothly:
                self._part(self.picture.pixels, before)[...] = old.pixels
            old.close()
        self._part(whole, (x, y, x + new.shape[1], y + new.shape[0]))[...] = new
        self.turn = Turn(self.picture.pixels, whole, smoothly, time.monotonic()) if smoothly else None
        if not self.turn:
            self.picture.pixels[...] = whole
        if not self.turn or box != before:
            self.blend(alpha, True)

    def _part(self, pixels, box):
        x, y = self.box[:2]
        return pixels[box[1] - y:box[3] - y, box[0] - x:box[2] - x]

    def go_on(self, alpha):
        """The next moment of a change that is under way."""
        self.picture.pixels[self.turn.part], over = self.turn.at(time.monotonic())
        if over:
            self.turn = None
        self.blend(alpha, True)

    def blend(self, alpha, new=False):
        """new: the picture isn't the one that Windows has. (If only the opacity is another one, that is all it is told)"""
        wt, p, place = self.wt, self.picture, (self.x + self.box[0], self.y + self.box[1])
        alpha = max(0, min(255, int(alpha)))
        if not new and self.told == (alpha, place):
            return
        new, self.told = new or not self.told or self.told[1] != place, (alpha, place)
        how = self.blend_function(0, 0, alpha, 1)         # opacity from the picture
        if new or not self.update(self.hwnd, None, None, None, None, None, 0, ctypes.byref(how), 2):
            at, size, source = wt.POINT(*place), wt.SIZE(p.w, p.h), wt.POINT(0, 0)
            self.update(self.hwnd, p.screen, ctypes.byref(at), ctypes.byref(size), p.dc, ctypes.byref(source), 0,
                        ctypes.byref(how), 2)

    def close(self):
        self.picture.close()


class Overlay:
    awake = False                    # other threads may say that there is something new
    page_at = 0.0                    # when it was last looked which page of the game's menus is open

    def __init__(self, cfg, inbox: queue.Queue, font_path=None, state=None, watch=None, game="genshin"):
        self.cfg, self.inbox, self.font_path = cfg, inbox, font_path
        self.game, self.look, self.game_talks, self.which_page = game, LOOKS[game], CHECKS[game], PAGES.get(game)
        self.page, self.next_page = None, 0.0    # the page of the game's menus that is open
        self.icons, self.leaving = Icons(), False    # ...or is about to open
        self.turns = game == "starrail"              # a game of battles in turns
        self.pointer, self.scene = False, False      # the mouse's pointer is there; no menu comes, but something else
        self.looks, self.look_takes = 0, 0.0         # how many times it was looked for them, seconds for one
        self.covered = 0.0               # since when the game has been writing something itself
        self.hushed = False              # ours is out of sight because of that
        self.off = False                 # turned off for now with a key
        self.stepped = time.monotonic()
        self.state = state if state is not None else {}
        self.state.setdefault("game_active", True)
        self.watch = watch or (GameWatch() if sys.platform == "win32" else None)
        self.items = []
        self.last_img = None
        self.keys_pressed = queue.Queue()
        self.game_busy_until = 0.0
        self.next_check = self.next_look = self.next_settings = 0.0
        self.settings_at = config.changed_at()
        self.alpha = self.target_alpha = 0.0
        self.hwnd = self.layer = None
        self.eyes = ()                   # pictures to look at the game with
        self.hidden_from_capture = False
        with BehindTheGame():
            self.root = tk.Tk()
            self.root.withdraw()             # stays hidden until the window is made see-through
            self.root.title("Absolute Subs subtitles")          # (not that of the settings window: see settings.main)
            self.root.overrideredirect(True)
            self.root.attributes("-topmost", True)
            self.root.geometry("1x1+0+0")
            self.root.update_idletasks()     # (this makes the window)
            if sys.platform == "win32":
                self._setup_window()
            self.place((0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()))
            self.root.deiconify()
        self.root.bind("<<Said>>", self._woken)
        self.clock, self.ticking = self.root.register(self._tick), None      # (once: root.after would do it for every step)
        self._go_on_in(30)
        self.root.after(2000, self._keep_on_top)
        if sys.platform == "win32" and any(cfg.get(k) for k in ("off_key", "screenshot_key", "tune_keys")):
            threading.Thread(target=self._hotkey_loop, daemon=True).start()

    # ---------- the window ----------
    def _setup_window(self):
        from ctypes import wintypes as wt

        u = self.user = ctypes.WinDLL("user32")
        u.GetParent.argtypes, u.GetParent.restype = [wt.HWND], wt.HWND
        u.GetWindowLongW.argtypes, u.GetWindowLongW.restype = [wt.HWND, ctypes.c_int], ctypes.c_long
        u.SetWindowLongW.argtypes, u.SetWindowLongW.restype = [wt.HWND, ctypes.c_int, ctypes.c_long], ctypes.c_long
        u.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
        u.SetWindowDisplayAffinity.argtypes, u.SetWindowDisplayAffinity.restype = [wt.HWND, wt.DWORD], wt.BOOL
        self.hwnd = u.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        style = u.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        u.SetWindowLongW(self.hwnd, GWL_EXSTYLE,
                         style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)

    def _show_to_recorders(self):
        """Our window is left out of screen pictures, so that the look for the game's own subtitles doesn't
        see ours; recordings and streams don't show it either then, unless the user wants them to."""
        if self.hwnd:
            wanted = 0 if self.cfg.get("in_recordings") else WDA_EXCLUDEFROMCAPTURE
            done = bool(self.user.SetWindowDisplayAffinity(self.hwnd, wanted))
            self.hidden_from_capture = done and wanted != 0

    def place(self, rect):
        """The game's picture is there now (x, y, width, height on the screen)."""
        self.rect = rect
        x, y, w, h = rect
        self.k = k = scale_of(w, h)
        top = max(0, int(h - STRIP_TOP * k))
        self.x, self.y = x, y + top
        self.renderer = self.look(self.cfg, self.font_path, w, max(1, h - top), k, int(h - BASELINE * k + 0.5) - top)
        self.items, self.alpha, self.target_alpha = [], 0.0, 0.0
        if self.hwnd:
            for old in (self.layer, *self.eyes) if self.layer else ():
                old.close()
            self.layer = _Layer(self.hwnd, self.x, self.y)
            self.eyes = [Picture(int(a * k) + 2, int(b * k) + 2) for a, b in LOOKED_AT]
            self._show_to_recorders()

    def _keep_on_top(self):
        if self.hwnd:
            self.user.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        self.root.after(2000, self._keep_on_top)

    def _stand(self, lifted=False, above=False):
        """Where our window is: as usual, a little higher (clear of the game's own text), or at the very top (what is
        said while a team is put together is written above it)."""
        y = self.rect[1] if above else self.y - (int(LIFT * self.k) if lifted else 0)
        if self.layer and self.layer.y != y:
            if above or self.layer.y == self.rect[1]:
                self.alpha = 0.0                      # another place altogether: it goes here and comes there
                self.layer.blend(0)
            self.layer.y = y
            if self.alpha > 0:
                self.layer.blend(self.alpha)

    def _redraw(self, smoothly=0.0):
        shown = [dict(i, text=i["chunks"][i["ci"]]) if i.get("chunks") else i for i in self.items]
        self.last_img = self.renderer.draw(shown) if shown else None
        if self.layer:
            self.layer.push(self.last_img, self.alpha, smoothly if self.alpha > 0 else 0.0)

    # ---------- how long a subtitle stays ----------
    def read_time(self, text):
        """Time to read the text (reading_cps characters a second), at least min_seconds."""
        cps = max(5.0, float(self.cfg.get("reading_cps", 17)))
        if any("\u3000" <= c <= "\u9fff" for c in text):
            cps *= 0.45                  # a Chinese or Japanese character says more than a letter
        return min(15.0, max(float(self.cfg.get("min_seconds", 1.5)), 0.4 + len(text) / cps))

    def _expiry(self, item):
        """When a subtitle goes: once the character has finished saying it (plus linger_after_speech),
        but never before there was time to read it. If they were cut off, at once."""
        if item.get("cut"):
            return 0.0
        now = time.monotonic()
        if "start_at" in item and not item.get("done"):
            # still being said, or pausing: the listener will tell when it's over
            quiet = now - max(self.state.get("voice_at") or 0.0, item["shown_at"])
            return float("inf") if quiet < 6.0 else 0.0
        ch = item.get("chunks")
        if ch and item["ci"] < len(ch) - 1:
            return float("inf")          # portions still to come
        if ch:
            end = item["ci_since"] + self._portion_min(ch[-1], item.get("ci_live"))
        else:
            end = item["shown_at"] + self.read_time(item["text"])
        if "voice_end" not in item:
            return end
        return max(end, item["voice_end"] + max(0.0, float(self.cfg.get("linger_after_speech", 1.0))))

    # ---------- long lines: portions in step with the speech ----------
    def _portion_min(self, text, live):
        """How long a portion stays at least: a quick glance while it's being said (you hear it too),
        full reading time if the voice is already over."""
        return max(1.0, 0.3 + (self.read_time(text) - 0.4) * 0.6) if live else self.read_time(text)

    def _portion_target(self, item, now):
        """Which portion the speech has reached. In a pause it waits; only when the whole line has
        been said (it was recognised late) do the rest follow one after another."""
        if "start_at" not in item or item.get("done"):
            return len(item["chunks"]) - 1
        voice = max(self.state.get("voice_at") or 0.0, item["start_at"])
        f = max((min(now, voice) + 0.3 - item["start_at"]) / max(0.5, item["est"]), item.get("progress") or 0.0)
        return max([k for k, fs in enumerate(item["fracs"]) if fs <= f] or [0])

    def _step_portions(self, now):
        changed = False
        for i in self.items:
            ch = i.get("chunks")
            if not ch or i.get("cut") or i["ci"] >= len(ch) - 1:
                continue
            live = not i.get("done")
            if self._portion_target(i, now) > i["ci"] and now - i["ci_since"] >= self._portion_min(ch[i["ci"]], live):
                i["ci"] += 1
                i["ci_since"], i["ci_live"] = now, live
                changed = True
        return changed

    def _receive(self, sub, now):
        """A message from the listener. True if what is on screen changes."""
        same = [i for i in self.items if i["text"] == sub["text"] and not i.get("cut")]
        if sub.get("status"):
            for i in same:
                if sub["status"] == "cut" and i.get("battle"):
                    # nobody is cut off in a turn-based battle: the noise has drowned them. Until they must be done
                    end = i.get("start_at", now) + i.get("est", 0.0)
                    i.update(done=True, voice_end=max(sub["voice_end"], min(end, sub["voice_end"] + 2.5)))
                elif sub["status"] == "cut":
                    i["cut"] = True
                else:
                    i.update(done=True, voice_end=sub["voice_end"])
            return False
        sub = dict(sub, shown_at=now)
        ch = self.renderer.portions(sub)
        if len(ch) > 1:
            total = float(sum(len(c) for c in ch))
            fr, acc = [], 0
            for c in ch:
                fr.append(acc / total)
                acc += len(c)
            # heard from the middle of the line: start with the portion they are at
            ci = max(k for k, f in enumerate(fr) if f <= (sub.get("p0") or 0.0) + 0.05)
            if same and same[-1].get("chunks") and not sub.get("done"):
                ci = max(ci, same[-1]["ci"]) if (sub.get("p0") or 0.0) > 0.05 else ci
            sub.update(chunks=ch, fracs=fr, ci=ci, ci_since=now, ci_live=not sub.get("done", True),
                       rows=max(len(self.renderer.rows(sub, c)) for c in ch))
            if same and same[-1].get("chunks") and same[-1]["ci"] == ci and ci > 0:
                sub["ci_since"] = same[-1]["ci_since"]   # the same portion stays: don't start its time anew
        self.items = ([i for i in self.items if i not in same] + [sub])[-max(1, int(self.cfg["max_lines"])):]
        return True

    # ---------- keys (Alt+H; others only if set in config.json) ----------
    def _hotkey_loop(self):
        """Global keys, registered only while the game is in front (elsewhere they work as usual). In a game that runs as
        administrator, as both may, Windows tells us of combinations only, not of a key by itself, unless we do, too."""
        from ctypes import wintypes as wt

        u = ctypes.WinDLL("user32")
        u.RegisterHotKey.argtypes, u.RegisterHotKey.restype = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT], wt.BOOL
        u.UnregisterHotKey.argtypes, u.UnregisterHotKey.restype = [wt.HWND, ctypes.c_int], wt.BOOL
        u.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
        u.GetMessageW.restype = wt.BOOL
        u.SetTimer.argtypes, u.SetTimer.restype = [wt.HWND, ctypes.c_size_t, wt.UINT, ctypes.c_void_p], ctypes.c_size_t
        tune = [k.strip() for k in str(self.cfg.get("tune_keys") or "").split(",") if k.strip()]
        specs = {1: ("screenshot", self.cfg.get("screenshot_key")), 4: ("off", self.cfg.get("off_key"))}
        if len(tune) == 2:
            specs[2], specs[3] = ("less", tune[0]), ("more", tune[1])
        keys = {i: (name, spec, parse_key(spec)) for i, (name, spec) in specs.items() if spec}
        u.SetTimer(None, 0, 250, None)
        registered, warned, waited, asked = set(), set(), 0, False
        msg = wt.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0113:    # WM_TIMER
                want = self.state.get("game_active", True)
                if want and not asked and self.state.get("game_pid"):
                    asked = True
                    alone = [spec for _, spec, (mods, _) in keys.values() if not mods]
                    if alone and above_us(self.state["game_pid"]):
                        print(f"   (the game has more rights than we do, and Windows won't tell us of {', '.join(alone)} there: "
                              "in config.json, choose combinations with Alt or Ctrl)")
                if want and len(registered) < len(keys):     # (the other game's subtitles may have only just let go of them)
                    waited += 1
                    for i, (name, spec, (mods, vk)) in keys.items():
                        if i in registered:
                            continue
                        if vk and u.RegisterHotKey(None, i, mods | 0x4000, vk):      # MOD_NOREPEAT
                            registered.add(i)
                        elif i not in warned and waited > 8:
                            warned.add(i)
                            print(f"   (key {spec} is taken by another program: choose another in config.json)")
                elif not want and registered:
                    for i in registered:
                        u.UnregisterHotKey(None, i)
                    registered, waited = set(), 0
            elif msg.message == 0x0312:  # WM_HOTKEY
                name = keys.get(int(msg.wParam), ("",))[0]
                if name:
                    self.keys_pressed.put(name)
                    self.wake()

    def _turn_off(self):
        """...or on again. A word about it is shown for a moment."""
        self.off = not self.off
        say = words.of(self.state.get("text"))["in_game_off" if self.off else "in_game_on"]
        self.items = [dict(speaker="", text=say, shown_at=time.monotonic(), notice=True)]
        if not self.off:                 # what is being said right now was told while ours were off: the finder tells it again
            self.state["left"] = self.state.get("left", 0) + 1

    def _tune(self, step):
        v = round(max(0.0, min(4.0, float(self.cfg.get("linger_after_speech", 1.0)) + step)), 2)
        self.cfg["linger_after_speech"] = v
        print(f"   Subtitles stay {v:.2f} s after the voice ends")
        try:
            config.save(linger_after_speech=v)
            self.settings_at = config.changed_at()
        except OSError as e:
            print(f"   (couldn't save it: {e})")

    def _screenshot(self):
        from PIL import Image

        try:
            x, y, w, h = self.rect
            shot = Image.fromarray(grab(x, y, w, h)).convert("RGBA")      # our own window isn't in it
            if self.last_img is not None and self.alpha > 0 and self.hidden_from_capture:
                ours, (left, top) = self.last_img
                if self.alpha < 255:
                    ours = ours.copy()
                    ours.putalpha(ours.getchannel("A").point(lambda v: v * int(self.alpha) // 255))
                shot.alpha_composite(ours, (left, top + max(0, (self.layer.y if self.layer else self.y) - y)))
            folder = os.path.join(pictures_folder(), "Absolute Subs")
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, time.strftime("Absolute Subs %Y-%m-%d %H-%M-%S.png"))
            shot.convert("RGB").save(path)
            print(f"   Screenshot saved: {path}")
        except Exception as e:
            print(f"   (screenshot failed: {e})")

    # ---------- the game's own subtitles ----------
    def _game_writes(self, fight):
        """Is the game writing something itself? (See gamecheck: 0, 1 or 2)"""
        return self.game_talks(self._see, *self.rect[2:], self.k, fight)

    def _see(self, b, which=0):
        """What is on this part (left, top, right, bottom) of the game's picture, until this eye is used again."""
        w, h, eye = b[2] - b[0], b[3] - b[1], self.eyes[which]
        return grab(self.rect[0] + b[0], self.rect[1] + b[1], w, h, eye if w <= eye.w and h <= eye.h else None)

    def _make_way(self, now, coming=None):
        """Is the game writing something itself? Ours goes at once then. If it was only a flash that looked like text
        (in battles they do), it is back a moment later; if not, it is over, and what is said in the next two seconds
        isn't shown either: most likely it is the same line, or belongs to the same scene. coming: a line that is
        about to appear; it waits for a second look."""
        ours = coming or (self.items[-1] if self.items else None)
        self.next_check, self.hushed = now + (0.05 if coming else 0.1 if ours else 0.25), False     # (theirs may come later)
        if not (self.cfg["avoid_game_subtitles"] and self.hwnd and (self.hidden_from_capture or self.alpha == 0)):
            self.covered = 0.0               # (where recordings show ours, we would only see ourselves)
            return
        there = self._game_writes(ours.get("battle") if ours else None)
        self.covered = (self.covered or now) if there else 0.0
        if not there:
            return
        lasted = now - self.covered
        was = lasted >= (0.4 if not ours else 0.08 if there > 1 else 0.18)
        falls = any(i.get("falls") for i in self.items)
        page = bool(ours and (ours.get("page") or ours.get("seen_on")))
        if was:
            if now > self.game_busy_until + 15 and self.cfg["print_debug"]:
                print("   (the game is showing its own subtitles: ours are paused)")
            self.game_busy_until = now + 2.0
        if falls:
            self._stand(lifted=True)         # last words: above the game's own text, not away
        elif ours and not page:
            self.hushed = bool(coming) or there > 1 or lasted >= 0.08
        if self.hushed and self.items:
            self.alpha = self.target_alpha = 0.0
            if self.layer:
                self.layer.blend(0)
            if was:
                self.items = []
                self._redraw()
        if falls or page:
            self.covered = 0.0

    # ---------- the clock ----------
    def _follow_game(self):
        """Is the game in front (not minimised, not the desktop or another program), and where is it?"""
        if self.watch is None:
            return True
        found = self.watch.look()
        self.state["closing"] = found is None and self.watch.closed()
        if found is None:
            return False
        self.state["game_pid"] = found[0]
        if found[1] != self.rect:
            if found[1][2:] != self.rect[2:]:
                print(f"The game's picture: {found[1][2]} x {found[1][3]}")
            self.place(found[1])
        return True

    def _new_settings(self):
        """The settings window has been used while the game runs, or another language needs another font."""
        at, font = config.changed_at(), self.state.get("font") or self.font_path
        if at == self.settings_at and font == self.font_path:
            return
        if at != self.settings_at:
            self.settings_at = at
            self.cfg.update(config.load(self.game))
            self.state["settings"] = self.state.get("settings", 0) + 1
        self.font_path = font
        self.place(self.rect)

    # ---------- the pages of the game's menus ----------
    def _look_at_page(self, now):
        """Which page of the game's menus is open (None: none of them), or is one about to open? True if ours needs
        other letters there."""
        w, h = self.rect[2:]
        corner = Icons.region(w, h, self.k)

        def there(b):
            if b[0] >= corner[0] and b[1] >= corner[1] and b[2] <= corner[2] and b[3] <= corner[3]:
                return shot[b[1] - corner[1]:b[3] - corner[1], b[0] - corner[0]:b[2] - corner[0]]
            return self._see(b)

        begun = time.perf_counter()
        try:
            shot = self._see(corner, 1)
            self.page, self.page_at = self.which_page(there, w, h, self.k), now
            self.state["page"] = self.page is not None and not self.page.silent     # (tells the finder what may be said)
            bright = False
            if self.page is None:
                self.pointer = pointer_shown()
                self.leaving = self.icons.gone(shot, self.k, now, self.pointer)
                if not self.leaving or self.icons.gone_since == now:       # a battle, or in Genshin a great moment?
                    self.scene = self.leaving and (is_fight(there, w, h, self.k) if self.turns else self.icons.cut)
            else:
                self.leaving, self.scene, self.icons.gone_since, self.icons.last = False, False, 0.0, None
            if self.page is not None and self.items and not self.page.silent:
                above = any(i.get("team") and i.get("page") for i in self.items)
                bright = is_bright(there, w, h, self.k, above)
        except OSError:
            self.next_page = now + 0.3
            return False
        self.looks += 1
        self.look_takes += (time.perf_counter() - begun - self.look_takes) / min(self.looks, 10)
        if self.looks == 50 and self.cfg["print_debug"]:
            print(f"   (a look at the game's menus takes {1000 * self.look_takes:.1f} ms)")
        self.next_page = now + (max(0.03, 3 * self.look_takes) if self.items else 0.3)
        ours = [i for i in self.items if i.get("page") and i.get("bright") != bright] if self.page else []
        for i in ours:
            i["bright"] = bright
        return bool(ours)

    def _at_home(self, item):
        """Whether this belongs on the page that is open now."""
        page = self.page
        if self.which_page is None or item.get("notice") or "team" not in item:
            return True
        if page is not None and page.silent:
            return False
        if item.get("page") or item.get("seen_on"):
            if page is None or (item.get("team") and not page.headed):
                return False
            if not item.get("seen_on") or not item["seen_on"].here:       # (it was still sliding in)
                item["seen_on"] = page
            return item["seen_on"].same(page)
        if item["team"]:                 # Genshin's newcomers speak in a menu, and still after it: in the one that is open
            if page is None or self.page_at < item.get("shown_at", 0.0):     # once they speak. Where they were chosen closes
                return True                                                  # just then, and that was seen before
            return item.setdefault("joined_on", page).same(page)
        # said in the world or in a battle: not over a menu, nor while one opens. (In a battle the icons also go when
        # somebody's great moment is shown)
        if page is not None or item.get("battle"):
            return page is None
        if not self.leaving:
            if self.icons.icons:
                item["left"] = False
            return not item.get("left")
        since, came = self.icons.gone_since, item.get("shown_at", 0.0)
        if self.turns:                 # a technique may begin a battle, or be a little scene of its own: no page comes
            stays = item.get("loud") and (self.scene or came > since and time.monotonic() - since > 0.8)
        else:                          # somebody's great moment is shown without a pointer; their words come during it
            stays = not self.pointer and (self.scene or came > since)
        if not stays:
            item["left"] = came <= since             # it doesn't come back before they do
        return bool(stays)

    def wake(self):
        """For another thread: there is something in the inbox, or a key was pressed."""
        if self.awake:
            try:
                self.root.event_generate("<<Said>>", when="tail")
            except (RuntimeError, tk.TclError):      # it is being closed
                pass

    def _woken(self, _):
        self.root.tk.call("after", "cancel", self.ticking)
        self._tick()

    def _tick(self):
        self._try_step()
        self._go_on_in(self._rest())

    def _go_on_in(self, milliseconds):
        self.ticking = self.root.tk.call("after", milliseconds, self.clock)

    def _rest(self):
        """How long until the next step, in milliseconds: with nothing on the screen, until a look is due."""
        if self.alpha != self.target_alpha or self.layer and self.layer.turn:
            return 8
        if self.items:
            return 15
        due = [self.next_look, self.next_settings]
        if self.state["game_active"]:
            due += [self.next_check, self.next_page if self.which_page and self.hwnd else float("inf")]
        return max(15, int(1000 * (min(due) - time.monotonic())) + 2)

    def _try_step(self):
        try:
            self._step()
        except Exception as e:
            if repr(e) != getattr(self, "_said", None):       # (once, not thirty times a second)
                self._said = repr(e)
                import traceback

                traceback.print_exc()

    def _step(self):
        changed = soon = False
        now = time.monotonic()
        try:
            while True:
                key = self.keys_pressed.get_nowait()
                if key == "screenshot":
                    self._screenshot()
                elif key == "off":
                    self._turn_off()
                    changed = True
                else:
                    self._tune(-0.25 if key == "less" else 0.25)
        except queue.Empty:
            pass
        if now >= self.next_settings:
            self.next_settings = now + 1.0
            self._new_settings()
        if now >= self.next_look:
            self.next_look = now + 0.05
            active = self._follow_game()
            if active != self.state["game_active"]:
                self.state["game_active"] = active
                if not active:
                    self._leave()
        if not self.state["game_active"]:
            self._nothing()
            return
        if not self.items:                   # (it may have slept: what comes now begins as gently as if it hadn't)
            self.stepped = max(self.stepped, now - 0.015)
        if now >= self.next_check:
            self._make_way(now)
        try:
            while True:
                sub = self.inbox.get_nowait()
                if sub.get("text") and not sub.get("status"):
                    if self.off:
                        continue
                    now = time.monotonic()
                    if sub.get("idle") and self.page is not None and not self.page.silent:
                        sub.update(seen_on=self.page, speaker="")       # on the page about them, where their name is
                    self._make_way(now, sub)      # before it appears: is the game writing something there?
                    busy = now < self.game_busy_until
                    if busy and not sub.get("falls") and not sub.get("page") and not sub.get("seen_on"):
                        if self.cfg["print_debug"]:
                            print("      (not shown: the game has its own text there)")
                        continue             # the game is already subtitling this moment
                    self._stand(lifted=busy and bool(sub.get("falls")), above=bool(sub.get("team") and sub.get("page")))
                    soon = True
                changed = self._receive(sub, time.monotonic()) or changed
        except queue.Empty:
            pass
        now = time.monotonic()
        if self.items:
            self.next_check = min(self.next_check, now + 0.1)
        if soon:                             # which page is open was seen a moment ago: first the words, then a look again
            self.next_page = min(self.next_page, now)
        elif self.which_page and self.hwnd and now >= self.next_page:
            changed = self._look_at_page(now) or changed
        smoothly = 0.13                      # another line: the words must be there at once
        if self._step_portions(now):
            changed, smoothly = True, 0.26   # the same line goes on
        alive = [i for i in self.items if self._expiry(i) > now]
        fading_out = not alive and self.items
        if alive != self.items and not fading_out:
            self.items = alive
            changed = True
        here = [self._at_home(i) for i in self.items]
        out_of_place = not all(here)
        if out_of_place and self.alpha == 0 and not fading_out:
            # what has been said to its end behind a menu isn't brought back when that is closed
            left = [i for i, at in zip(self.items, here) if at or not i.get("done")]
            if left != self.items:
                self.items = alive = left
                changed, out_of_place = True, not all(self._at_home(i) for i in left)
        self.target_alpha = 255.0 if alive and not out_of_place and not self.hushed else 0.0
        if changed:
            self._redraw(smoothly)
        turning = not changed and self.layer and self.layer.turn
        # it comes in a third of the time it goes; out of a menu's way it goes at once
        ms = self.cfg["fade_ms"] * (0.35 if self.alpha < self.target_alpha else 0.3 if out_of_place else 1.0)
        step, self.stepped = 255.0 * min(0.05, now - self.stepped) * 1000 / max(1, ms), now
        if self.alpha != self.target_alpha:
            if self.alpha < self.target_alpha:
                self.alpha = min(self.target_alpha, self.alpha + step)
            else:
                self.alpha = max(self.target_alpha, self.alpha - step)
            if self.layer:                   # (once in a step: whatever Windows is told may be on the screen at once)
                (self.layer.go_on if turning else self.layer.blend)(self.alpha)
            if self.alpha == 0 and fading_out:
                self.items = []
                self._stand()
                self._redraw()
        elif turning:
            self.layer.go_on(self.alpha)

    def _leave(self):
        """Another window is in front now: ours is out of its way at once. What somebody was saying isn't there any more
        when the user comes back to the game, unless they are still saying it then (the finder tells that)."""
        self.items, self.alpha, self.target_alpha = [], 0.0, 0.0
        self.state["left"] = self.state.get("left", 0) + 1
        if self.layer:
            self.layer.blend(0)
        self._stand()
        self._redraw()                       # (a change that was under way is over, too)

    def _nothing(self):
        """Nothing is shown away from the game."""
        try:
            while True:
                self.inbox.get_nowait()
        except queue.Empty:
            pass

    def run(self):
        self.root.after(0, lambda: setattr(self, "awake", True))
        self.root.mainloop()
        self.awake = False

    def stop(self):
        try:
            self.root.after(0, self.root.destroy)
        except (tk.TclError, RuntimeError):
            pass


_VK = {**{f"F{i}": 0x6F + i for i in range(1, 25)}, "PRINTSCREEN": 0x2C, "PRTSC": 0x2C, "PAUSE": 0x13,
       "SCROLLLOCK": 0x91, "INSERT": 0x2D, "HOME": 0x24, "END": 0x23, "PAGEUP": 0x21, "PAGEDOWN": 0x22}
_MODS = {"ALT": 1, "CTRL": 2, "CONTROL": 2, "STRG": 2, "SHIFT": 4, "WIN": 8}


def parse_key(spec):
    """'F8', 'ctrl+alt+s' -> (modifiers, virtual key)."""
    mods, vk = 0, 0
    for part in str(spec).upper().replace(" ", "").split("+"):
        if part in _MODS:
            mods |= _MODS[part]
        elif part in _VK:
            vk = _VK[part]
        elif len(part) == 1 and part.isalnum():
            vk = ord(part)
    return mods, vk


def pictures_folder():
    """The user's Pictures folder (follows OneDrive and moved folders)."""
    try:
        from ctypes import wintypes as wt

        class GUID(ctypes.Structure):
            _fields_ = [("a", wt.DWORD), ("b", wt.WORD), ("c", wt.WORD), ("d", ctypes.c_ubyte * 8)]

        fid = GUID(0x33E28130, 0x4E1E, 0x4676, (ctypes.c_ubyte * 8)(0x83, 0x5A, 0x98, 0x39, 0x5C, 0x3B, 0xC3, 0xBB))
        p = ctypes.c_void_p()
        shell, ole = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")
        shell.SHGetKnownFolderPath.argtypes = [ctypes.c_void_p, wt.DWORD, wt.HANDLE, ctypes.c_void_p]
        ole.CoTaskMemFree.argtypes, ole.CoTaskMemFree.restype = [ctypes.c_void_p], None
        if shell.SHGetKnownFolderPath(ctypes.byref(fid), 0, None, ctypes.byref(p)) == 0:
            path = ctypes.wstring_at(p)
            ole.CoTaskMemFree(p)
            return path
    except (AttributeError, OSError):
        pass
    return os.path.join(os.path.expanduser("~"), "Pictures")
