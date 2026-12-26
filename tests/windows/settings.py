"""The settings window on a real Windows: it opens whole and in front of a game, stays whole when it is put away and
taken back, and there is never a second one. Another language chosen at its globe is there at once, in every word.

    python tests/windows/settings.py
"""
import ctypes
import os
import json
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes as wt

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WINDOWLESS = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
GAME = """import tkinter as tk
r = tk.Tk()
r.overrideredirect(True)
r.geometry(f"{r.winfo_screenwidth()}x{r.winfo_screenheight()}+0+0")
r.configure(bg="navy")
r.after(300, r.focus_force)
r.mainloop()"""
MINIMIZE, RESTORE = 6, 9

u = ctypes.WinDLL("user32")
EACH = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
u.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
u.ShowWindow.argtypes, u.IsWindowVisible.argtypes, u.IsIconic.argtypes = [wt.HWND, ctypes.c_int], [wt.HWND], [wt.HWND]
u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [wt.POINT], wt.HWND
u.SetForegroundWindow.argtypes = [wt.HWND]


def owner(hwnd):
    pid = wt.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def windows(programs):
    """[(handle, width, height)] of their windows that can be seen"""
    pids, out = {p.pid for p in programs}, []

    def each(hwnd, _):
        name = ctypes.create_unicode_buffer(80)
        u.GetClassNameW(wt.HWND(hwnd), name, 80)
        if owner(hwnd) in pids and name.value == "TkTopLevel" and u.IsWindowVisible(hwnd):
            r = wt.RECT()
            u.GetWindowRect(hwnd, ctypes.byref(r))
            out.append((hwnd, r.right - r.left, r.bottom - r.top))
        return True

    u.EnumWindows(EACH(each), 0)
    return out


def in_front(hwnd):
    r = wt.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    top = u.WindowFromPoint(wt.POINT((r.left + r.right) // 2, (r.top + r.bottom) // 2))
    return owner(top) == owner(hwnd)


def cut_off(w):
    """[(a label, how much too wide it is)] of those that don't fit beside what is on their right"""
    out = []
    for row in w.rows.winfo_children() + [w.body.winfo_children()[-1]]:
        kids = row.winfo_children()
        if len(kids) > 1:
            left = kids[0].winfo_x() + kids[0].winfo_reqwidth() - min(k.winfo_x() for k in kids[1:])
            out += [(kids[0].cget("text"), left)] if left > 0 else []
    return out


def languages(check):
    os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()              # settings of its own
    sys.path.insert(0, ROOT)
    import numpy as np

    from absolutesubs import config, settings, tray, words
    from absolutesubs.window import grab

    settings.games_here = lambda: [("genshin", None), ("starrail", None)]
    codes, here, icon = list(words.LANGUAGES), words.language(), tray.Tray()
    def seen():
        """The picture above is on the screen as it was meant, the globe included."""
        w.root.lift()
        w.root.update()
        time.sleep(0.1)
        now = grab(w.preview.winfo_rootx(), w.preview.winfo_rooty(), *w.shown.size)
        return int((np.abs(now.astype(int) - np.asarray(w.shown)).max(axis=2) > 8).sum())

    w = settings.Window()
    w.root.attributes("-topmost", True)
    w.root.update()
    size, place = w.size, (w.root.winfo_x(), w.root.winfo_y())
    check("the window begins in the language of Windows", w.language == here and w.words == words.of(here), w.language)
    for code in codes[1:] + codes[:1]:
        w.menu.invoke(codes.index(code))                         # as if clicked
        w.root.attributes("-topmost", True)
        other = seen()
        check(f"{code}: the globe is there", not other and w.shown != w.picture, f"{other} pixels are different")
        with open(config.FILE, encoding="utf-8") as fh:
            kept = json.load(fh)["window_language"]
        icon._message(icon.hwnd, tray.WM_TIMER, 0, 0)
        said = [k.cget("text") for row in w.rows.winfo_children() for k in row.winfo_children() if k.winfo_class() == "Label"]
        mine = words.of(code)
        check(f"{code}: every row, the icon, and kept for the next time",
              {mine[k] for k in ("language", "size", "nickname", "names", "enemies", "background", "recordings")} <= set(said)
              and icon.words == mine and kept == ("" if code == here else code), kept)
        check(f"{code}: nothing is cut off, and it stays where it is", not cut_off(w)
              and abs(w.size[1] - size[1]) < 20 and (w.root.winfo_x(), w.root.winfo_y()) == place
              and (w.root.winfo_width(), w.root.winfo_height()) == w.size, [cut_off(w), w.size, w.root.winfo_x() - place[0]])
    w.root.destroy()
    icon.u.DestroyWindow(icon.hwnd)
    settings.Window._room = lambda self: size[1] - 40
    w = settings.Window()
    w.root.update()
    check("a low screen: the pictures give way", size[1] - 60 < w.size[1] <= size[1] - 40, w.size)
    w.root.destroy()


def main():
    wrong = 0

    def check(what, ok, more=""):
        nonlocal wrong
        wrong += not ok
        print(f"{'ok    ' if ok else 'FAILED'}  {what} {more}", flush=True)

    def click():
        opened.append(subprocess.Popen([WINDOWLESS, os.path.join(ROOT, "Absolute Subs.pyw"), "--settings"], cwd=ROOT))

    game = subprocess.Popen([sys.executable, "-c", GAME])
    time.sleep(2)
    opened = []
    try:
        for again in (None, 0.2, 0.5, 1.5):                      # one click, or another one so much later
            opened.clear()
            click()
            if again:
                time.sleep(again)
                click()
            time.sleep(3)
            now = windows(opened)
            name = f"clicked again after {again} s" if again else "opened"
            check(f"{name}: one whole window", len(now) == 1 and now[0][1] > 400 and now[0][2] > 400, [x[1:] for x in now])
            if len(now) == 1:
                hwnd = now[0][0]
                check(f"{name}: in front of the game", in_front(hwnd))
                u.ShowWindow(hwnd, MINIMIZE)
                time.sleep(1)
                u.ShowWindow(hwnd, RESTORE)
                time.sleep(1)
                back = windows(opened)
                check(f"{name}: put away and taken back, as large as before", [x[1:] for x in back] == [now[0][1:]],
                      [x[1:] for x in back])
            for p in opened:
                p.kill()
                p.wait()
            time.sleep(0.5)
    finally:
        game.kill()
    languages(check)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
