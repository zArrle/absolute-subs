"""The icon beside the clock: waits for a game and starts a session for it. Plain Windows calls, so that
it takes next to nothing while nobody is playing."""
import ctypes
import os
import sys
import time
from ctypes import wintypes as wt

from . import config, texts, words
from .gameaudio import find_process, find_processes
from .startup import start
from .window import GAMES

LRESULT = ctypes.c_ssize_t
WNDPROC = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
CLASS = "AbsoluteSubsTray"
WM_DESTROY, WM_CLOSE, WM_COMMAND, WM_TIMER, WM_LBUTTONUP, WM_RBUTTONUP = 0x0002, 0x0010, 0x0111, 0x0113, 0x0202, 0x0205
WM_ICON, WM_SHOW_SETTINGS = 0x8001, 0x8002
SETTINGS, LOG, QUIT, NEW = 1, 2, 3, 4
EVERY = 2.0                       # seconds between looks for a game


class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("proc", WNDPROC), ("extra", ctypes.c_int), ("window_extra", ctypes.c_int),
                ("instance", wt.HINSTANCE), ("icon", wt.HICON), ("cursor", wt.HANDLE), ("background", wt.HBRUSH),
                ("menu", wt.LPCWSTR), ("name", wt.LPCWSTR)]


class ICONDATA(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("hwnd", wt.HWND), ("id", wt.UINT), ("flags", wt.UINT), ("message", wt.UINT),
                ("icon", wt.HICON), ("tip", wt.WCHAR * 128), ("state", wt.DWORD), ("state_mask", wt.DWORD),
                ("info", wt.WCHAR * 256), ("version", wt.UINT), ("title", wt.WCHAR * 64), ("info_flags", wt.DWORD),
                ("guid", ctypes.c_ubyte * 16), ("balloon", wt.HICON)]


def _libraries():
    u, s, k = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("shell32"), ctypes.WinDLL("kernel32")
    for f, args, res in (
            (k.GetModuleHandleW, [wt.LPCWSTR], wt.HMODULE),
            (u.RegisterClassW, [ctypes.POINTER(WNDCLASS)], wt.ATOM),
            (u.CreateWindowExW, [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID], wt.HWND),
            (u.DefWindowProcW, [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM], LRESULT),
            (u.DestroyWindow, [wt.HWND], wt.BOOL),
            (u.PostQuitMessage, [ctypes.c_int], None),
            (u.GetMessageW, [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT], wt.BOOL),
            (u.TranslateMessage, [ctypes.POINTER(wt.MSG)], wt.BOOL),
            (u.DispatchMessageW, [ctypes.POINTER(wt.MSG)], LRESULT),
            (u.PostMessageW, [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM], wt.BOOL),
            (u.FindWindowW, [wt.LPCWSTR, wt.LPCWSTR], wt.HWND),
            (u.RegisterWindowMessageW, [wt.LPCWSTR], wt.UINT),
            (u.SetTimer, [wt.HWND, ctypes.c_size_t, wt.UINT, ctypes.c_void_p], ctypes.c_size_t),
            (u.LoadImageW, [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT], wt.HANDLE),
            (u.GetSystemMetrics, [ctypes.c_int], ctypes.c_int),
            (u.CreatePopupMenu, [], wt.HMENU),
            (u.AppendMenuW, [wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR], wt.BOOL),
            (u.SetMenuDefaultItem, [wt.HMENU, wt.UINT, wt.UINT], wt.BOOL),
            (u.TrackPopupMenu, [wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, wt.LPVOID],
             wt.BOOL),
            (u.DestroyMenu, [wt.HMENU], wt.BOOL),
            (u.GetCursorPos, [ctypes.POINTER(wt.POINT)], wt.BOOL),
            (u.SetForegroundWindow, [wt.HWND], wt.BOOL),
            (u.AllowSetForegroundWindow, [wt.DWORD], wt.BOOL),
            (s.Shell_NotifyIconW, [wt.DWORD, ctypes.POINTER(ICONDATA)], wt.BOOL)):
        f.argtypes, f.restype = args, res
    return u, s, k


def ask_running_one():
    """Ask the icon that is already there to open the settings. False if there is none."""
    u, _, _ = _libraries()
    hwnd = u.FindWindowW(CLASS, None)
    return bool(hwnd) and bool(u.PostMessageW(hwnd, WM_SHOW_SETTINGS, 0, 0))


class Sessions:
    """Starts a session for every game that appears (both may be open at once), and not again for a game whose session
    has ended."""

    def __init__(self, find, begin):
        """find() -> {a game: its process number}; begin(a game) -> its session"""
        self.find, self.begin = find, begin
        self.running, self.done, self.failed = {}, {}, False

    def look(self):
        """True if something has changed."""
        changed, games = False, self.find()
        for game, session in list(self.running.items()):
            code = session.poll()
            if code is not None:
                del self.running[game]
                self.failed, changed = code != 0, True
        for game, pid in games.items():
            if game not in self.running and self.done.get(game) != pid:
                self.done[game], self.failed = pid, False
                self.running[game], changed = self.begin(game), True
        return changed

    def end(self):
        for session in self.running.values():
            session.terminate()


def forget_notices():
    """Windows writes down which programs have said something beside the clock. Takes our name out again, so that
    nothing is left of a program that was never installed."""
    import winreg

    here, names, settings = winreg.HKEY_CURRENT_USER, r"Software\Classes\AppUserModelId", \
        r"Software\Microsoft\Windows\CurrentVersion\Notifications\Settings"
    try:
        with winreg.OpenKey(here, names) as k:
            all_ = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
    except OSError:
        return
    for name in all_:
        try:
            with winreg.OpenKey(here, f"{names}\\{name}") as k:
                ours = name.startswith("NotifyIconGeneratedAumid_") and winreg.QueryValueEx(k, "DisplayName")[0] == "Absolute Subs"
            for where in (names, settings) if ours else ():
                winreg.DeleteKey(here, f"{where}\\{name}")
        except OSError:
            pass                                             # it isn't there (any more)


class Tray:
    def __init__(self, show_settings=False, tell=False):
        """tell: say in a corner of the screen that it is waiting now."""
        self.words, self.changed = words.of_program(), config.changed_at()
        self.u, self.s, k = _libraries()
        self.sessions = Sessions(lambda: find_processes(GAMES), lambda game: start("--session", game))
        self.asked = 0.0                                     # when the settings were asked for the last time
        self.instance = k.GetModuleHandleW(None)
        self.proc = WNDPROC(self._message)                  # (kept, or Windows would call freed memory)
        self.back = self.u.RegisterWindowMessageW("TaskbarCreated")
        cls = WNDCLASS(proc=self.proc, instance=self.instance, name=CLASS)
        if not self.u.RegisterClassW(ctypes.byref(cls)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.hwnd = self.u.CreateWindowExW(0, CLASS, "Absolute Subs", 0, 0, 0, 0, 0, None, None, self.instance, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        icon = os.path.join(config.PROGRAM, "absolutesubs", "icon.ico")
        self.icon = self.u.LoadImageW(None, icon, 1, self.u.GetSystemMetrics(49), self.u.GetSystemMetrics(50), 0x10)
        self._show_icon()
        self.u.SetTimer(self.hwnd, 1, int(EVERY * 1000), None)
        if show_settings:
            start("--settings")
        elif tell and not find_process(GAMES):
            self._icon(1, 0x10, title=self.words["wait"], info=self.words["hint"], balloon=self.icon, info_flags=4)

    def _icon(self, do, flags, **what):
        d = ICONDATA(size=ctypes.sizeof(ICONDATA), hwnd=self.hwnd, id=1, flags=flags, **what)
        return self.s.Shell_NotifyIconW(do, ctypes.byref(d))

    def _state(self):
        return self.words["on" if self.sessions.running else "wait"]

    def _other_words(self):
        """True if another language has been chosen in the settings window."""
        at, before = config.changed_at(), self.words
        if at != self.changed:
            self.changed, self.words = at, words.of_program()
        return self.words != before

    def _show_icon(self):
        for _ in range(10):                                  # right after Windows starts it may not take it yet
            if self._icon(0, 1 | 2 | 4, message=WM_ICON, icon=self.icon, tip=f"Absolute Subs\n{self._state()}"):
                return
            time.sleep(1.0)

    def _message(self, hwnd, message, w, l):
        try:
            if message == WM_TIMER:
                other_words, changed = self._other_words(), self.sessions.look()
                if other_words or changed:
                    self._icon(1, 4, tip=f"Absolute Subs\n{self._state()}")
                if changed and self.sessions.failed:
                    self._icon(1, 0x10, info=self.words["failed"], title="Absolute Subs", info_flags=2)
                return 0
            if message == WM_ICON and l in (WM_LBUTTONUP, WM_RBUTTONUP):
                self._settings() if l == WM_LBUTTONUP else self._menu()
                return 0
            if message == WM_SHOW_SETTINGS:
                self._settings()
                return 0
            if message == WM_COMMAND:
                self._chosen(w & 0xFFFF)
                return 0
            if message == self.back:                         # Explorer was restarted
                self._show_icon()
                return 0
            if message == WM_DESTROY:
                self._icon(2, 0)
                self.u.PostQuitMessage(0)
                return 0
        except Exception:
            import traceback

            traceback.print_exc()
        return self.u.DefWindowProcW(hwnd, message, w, l)

    def _settings(self):
        now = time.monotonic()
        if now - self.asked > 1.0:                           # (a double click is two clicks)
            self.asked = now
            self.u.SetForegroundWindow(self.hwnd)            # we have been clicked, so Windows lets us...
            self.u.AllowSetForegroundWindow(0xFFFFFFFF)      # ...and now the window we open may come to the front, too
            start("--settings")

    def _menu(self):
        self._other_words()
        m = self.u.CreatePopupMenu()
        self.u.AppendMenuW(m, 1, 0, self._state())           # grey: just says how things are
        self.u.AppendMenuW(m, 0x800, 0, None)
        new = texts.newer_program()
        if new:
            self.u.AppendMenuW(m, 0, NEW, self.words["new"].format(new))
        self.u.AppendMenuW(m, 0, SETTINGS, self.words["settings"])
        if config.newest_log():
            self.u.AppendMenuW(m, 0, LOG, self.words["log"])
        self.u.AppendMenuW(m, 0, QUIT, self.words["quit"])
        self.u.SetMenuDefaultItem(m, SETTINGS, 0)
        p = wt.POINT()
        self.u.GetCursorPos(ctypes.byref(p))
        self.u.SetForegroundWindow(self.hwnd)                # or the menu wouldn't close by itself
        self.u.TrackPopupMenu(m, 0x20, p.x, p.y, 0, self.hwnd, None)
        self.u.PostMessageW(self.hwnd, 0, 0, 0)
        self.u.DestroyMenu(m)

    def _chosen(self, what):
        if what == SETTINGS:
            self._settings()
        elif what == LOG:
            os.startfile(config.newest_log())
        elif what == NEW:
            os.startfile(f"{texts.PAGE}/releases/latest")
        elif what == QUIT:
            self.sessions.end()
            settings = self.u.FindWindowW("TkTopLevel", "Absolute Subs")
            if settings:                                     # nothing of the program stays open
                self.u.PostMessageW(settings, WM_CLOSE, 0, 0)
            self.u.DestroyWindow(self.hwnd)

    def run(self):
        msg = wt.MSG()
        while self.u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            self.u.TranslateMessage(ctypes.byref(msg))
            self.u.DispatchMessageW(ctypes.byref(msg))


def main(show_settings=False):
    from .session import log_quietly, only_one

    if not only_one("AbsoluteSubsTray"):
        if show_settings:
            ask_running_one()
        return 0
    log_quietly("icon")
    # started by hand: with its window until the first game, without it from then on
    used = os.path.exists(os.path.join(config.USER, "learned", "games.json"))
    Tray(show_settings and not used, tell=show_settings).run()
    if config.PORTABLE:
        forget_notices()
    return 0


if __name__ == "__main__":
    sys.exit(main())
