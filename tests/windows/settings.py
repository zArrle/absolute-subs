"""The settings window on a real Windows: it opens whole and in front of a game, stays whole when it is put away and
taken back, and there is never a second one.

    python tests/windows/settings.py
"""
import ctypes
import os
import subprocess
import sys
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
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
