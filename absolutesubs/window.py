"""The game's window: is it the one being used, where is its picture, and what is on it."""
import ctypes
import glob
import os
import sys

import numpy as np

from .programs import GAMES

TITLES = {"GenshinImpact.exe": ("Genshin Impact",), "YuanShen.exe": ("原神",),
          "StarRail.exe": ("Honkai: Star Rail", "崩坏：星穹铁道", "崩壞：星穹鐵道")}


def enable_dpi_awareness():
    """Real pixels on every monitor, whatever its scaling."""
    if sys.platform != "win32":
        return
    try:
        set_context = ctypes.windll.user32.SetProcessDpiAwarenessContext
        set_context.argtypes, set_context.restype = [ctypes.c_void_p], ctypes.c_int
        if set_context(-4):                     # per monitor, version 2
            return
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        ctypes.windll.user32.SetProcessDPIAware()


if sys.platform == "win32":
    from ctypes import wintypes as wt

    _u, _k, _g = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32"), ctypes.WinDLL("gdi32")
    _a = ctypes.WinDLL("advapi32")
    for f, args, res in (
            (_u.GetForegroundWindow, [], wt.HWND),
            (_u.IsIconic, [wt.HWND], wt.BOOL),
            (_u.IsWindow, [wt.HWND], wt.BOOL),
            (_u.GetWindowTextW, [wt.HWND, wt.LPWSTR, ctypes.c_int], ctypes.c_int),
            (_u.GetWindowThreadProcessId, [wt.HWND, ctypes.POINTER(wt.DWORD)], wt.DWORD),
            (_u.GetClientRect, [wt.HWND, ctypes.POINTER(wt.RECT)], wt.BOOL),
            (_u.ClientToScreen, [wt.HWND, ctypes.POINTER(wt.POINT)], wt.BOOL),
            (_u.GetDC, [wt.HWND], wt.HDC),
            (_u.ReleaseDC, [wt.HWND, wt.HDC], ctypes.c_int),
            (_k.OpenProcess, [wt.DWORD, wt.BOOL, wt.DWORD], wt.HANDLE),
            (_k.QueryFullProcessImageNameW, [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)], wt.BOOL),
            (_k.CloseHandle, [wt.HANDLE], wt.BOOL),
            (_k.GetCurrentProcessId, [], wt.DWORD),
            (_a.OpenProcessToken, [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)], wt.BOOL),
            (_a.GetTokenInformation, [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)], wt.BOOL),
            (_g.CreateCompatibleDC, [wt.HDC], wt.HDC),
            (_g.CreateDIBSection, [wt.HDC, ctypes.c_void_p, wt.UINT, ctypes.POINTER(ctypes.c_void_p), wt.HANDLE,
                                   wt.DWORD], wt.HBITMAP),
            (_g.SelectObject, [wt.HDC, wt.HGDIOBJ], wt.HGDIOBJ),
            (_g.DeleteObject, [wt.HGDIOBJ], wt.BOOL),
            (_g.DeleteDC, [wt.HDC], wt.BOOL),
            (_g.BitBlt, [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HDC, ctypes.c_int,
                         ctypes.c_int, wt.DWORD], wt.BOOL),
            (_g.GdiFlush, [], wt.BOOL)):
        f.argtypes, f.restype = args, res

    class CURSORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD), ("hCursor", wt.HANDLE), ("ptScreenPos", wt.POINT)]

    _u.GetCursorInfo.argtypes, _u.GetCursorInfo.restype = [ctypes.POINTER(CURSORINFO)], wt.BOOL

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                    ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                    ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                    ("biClrImportant", wt.DWORD)]


class Picture:
    """w x h pixels in memory (blue, green, red, opacity) that Windows can draw from and to."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        info = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32)        # rows from the top down
        self.screen = _u.GetDC(None)
        self.dc = _g.CreateCompatibleDC(self.screen)
        bits = ctypes.c_void_p()
        self.bitmap = _g.CreateDIBSection(self.dc, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
        if not self.bitmap:
            self.close()
            raise MemoryError(f"no memory for a picture of {w} x {h}")
        self._old = _g.SelectObject(self.dc, self.bitmap)
        self.pixels = np.ctypeslib.as_array(ctypes.cast(bits, ctypes.POINTER(ctypes.c_uint8)), (h, w, 4))

    def close(self):
        if self.dc:
            if self.bitmap:
                _g.SelectObject(self.dc, self._old)
                _g.DeleteObject(self.bitmap)
            _g.DeleteDC(self.dc)
            _u.ReleaseDC(None, self.screen)
            self.dc = self.pixels = None


def grab(x, y, w, h, picture=None):
    """What is on the screen there: h x w x 3 (red, green, blue). picture: one that is large enough, for whoever looks again
    and again: what is given then is a part of it, good until the next time."""
    p = picture or Picture(w, h)
    try:
        if picture:
            p.pixels[:h, :w] = 0                  # (what lies beside the screen is black)
        screen = _u.GetDC(None)
        done = _g.BitBlt(p.dc, 0, 0, w, h, screen, x, y, 0x00CC0020)      # SRCCOPY
        _u.ReleaseDC(None, screen)
        if not done:
            raise OSError("the screen can't be read")
        _g.GdiFlush()
        there = p.pixels[:h, :w, 2::-1]
        return there if picture else there.copy()
    finally:
        if not picture:
            p.close()


def pointer_shown():
    """Whether the mouse's pointer can be seen: the games hide it while the mouse turns the camera."""
    info = CURSORINFO(ctypes.sizeof(CURSORINFO))
    return bool(_u.GetCursorInfo(ctypes.byref(info)) and info.flags & 1)


def program_of(pid):
    """The file a running program was started from, or None."""
    if sys.platform != "win32":
        return None
    h = _k.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        size, path = wt.DWORD(1024), ctypes.create_unicode_buffer(1024)
        return path.value if _k.QueryFullProcessImageNameW(h, 0, path, ctypes.byref(size)) else None
    finally:
        _k.CloseHandle(h)


def _is_administrator(pid):
    """Whether a program runs with an administrator's rights. None if Windows doesn't tell us."""
    h, token = _k.OpenProcess(0x1000, False, pid), wt.HANDLE()
    if not h:
        return None
    try:
        if not _a.OpenProcessToken(h, 8, ctypes.byref(token)):                       # TOKEN_QUERY
            return None
        yes, size = wt.DWORD(), wt.DWORD()
        done = _a.GetTokenInformation(token, 20, ctypes.byref(yes), 4, ctypes.byref(size))      # TokenElevation
        _k.CloseHandle(token)
        return bool(yes.value) if done else None
    finally:
        _k.CloseHandle(h)


def above_us(pid):
    """Whether that program has rights we don't have. (Windows tells nothing about those that do)"""
    return sys.platform == "win32" and not _is_administrator(_k.GetCurrentProcessId()) and _is_administrator(pid) is not False


def _launcher_folders():
    """Where the games' launcher (HoYoPlay) says they are, and where it puts them by itself."""
    if sys.platform != "win32":
        return
    import winreg

    def inside(key):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                return [f"{key}\\{winreg.EnumKey(k, i)}" for i in range(winreg.QueryInfoKey(k)[0])]
        except OSError:
            return []

    for base in (r"Software\Cognosphere\HYP", r"Software\miHoYo\HYP"):
        for game in (g for version in inside(base) for g in inside(version)):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, game) as k:
                    yield str(winreg.QueryValueEx(k, "GameInstallPath")[0])
            except OSError:
                continue
    for drive in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        yield from glob.glob(rf"{drive}:\Program Files\HoYoPlay\games\*")
        yield from glob.glob(rf"{drive}:\HoYoPlay\games\*")


def installed(program, folders=None):
    """The file of a game, looked for where it is usually installed: for when Windows doesn't tell where the
    running one is. None if it isn't there."""
    for folder in _launcher_folders() if folders is None else folders:
        path = os.path.join(folder, program)
        if os.path.isfile(path):
            return path
    return None


class GameWatch:
    """Looks a few times a second whether the game is in front."""

    def __init__(self, games=GAMES):
        self._names, self._titles = {g.lower() for g in games}, {t for g in games for t in TITLES.get(g, ())}
        self._last = (None, None)        # window, the game's process number (None: it isn't a game)
        self._game = None                # the game's window when it was last in front

    def closed(self):
        """The game's window is gone (not just minimised): it is being closed."""
        return self._game is not None and not _u.IsWindow(self._game)

    def look(self):
        """(process number, (x, y, width, height) of its picture on the screen) of the game in front, or None."""
        if sys.platform != "win32":
            return None
        hwnd = _u.GetForegroundWindow()
        if not hwnd or _u.IsIconic(hwnd):
            return None
        last = self._last                # (another thread may be asking at the same time)
        if last[0] != hwnd:
            pid = wt.DWORD()
            _u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            exe = program_of(pid.value)
            if exe is None:              # Windows won't tell: go by the title
                title = ctypes.create_unicode_buffer(256)
                _u.GetWindowTextW(hwnd, title, 256)
                ours = title.value.strip() in self._titles
            else:
                ours = exe.replace("/", "\\").rsplit("\\", 1)[-1].lower() in self._names
            last = self._last = (hwnd, pid.value if ours else None)
        if last[1] is None:
            return None
        r, p = wt.RECT(), wt.POINT(0, 0)
        if not _u.GetClientRect(hwnd, ctypes.byref(r)) or not _u.ClientToScreen(hwnd, ctypes.byref(p)):
            self._last = (None, None)
            return None
        if r.right < 320 or r.bottom < 180:
            return None                  # still being opened
        self._game = hwnd
        return last[1], (p.x, p.y, r.right, r.bottom)
