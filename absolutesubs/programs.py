"""Which programs are running. (Without numpy: the icon beside the clock is there all day, and needs no more than this)"""
import ctypes
import sys
import time

GAMES = ("GenshinImpact.exe", "YuanShen.exe", "StarRail.exe")

if sys.platform == "win32":
    from ctypes import wintypes as wt

    class Entry(ctypes.Structure):
        _fields_ = [("size", wt.DWORD), ("usage", wt.DWORD), ("pid", wt.DWORD), ("heap", ctypes.c_size_t),
                    ("module", wt.DWORD), ("threads", wt.DWORD), ("parent", wt.DWORD), ("priority", wt.LONG),
                    ("flags", wt.DWORD), ("exe", wt.WCHAR * 260)]

    _k = ctypes.WinDLL("kernel32")
    _k.CreateToolhelp32Snapshot.argtypes, _k.CreateToolhelp32Snapshot.restype = [wt.DWORD, wt.DWORD], wt.HANDLE
    _k.Process32FirstW.argtypes = _k.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(Entry)]
    _k.K32EnumProcesses.argtypes = [ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)]
    _k.CloseHandle.argtypes = [wt.HANDLE]


def _with_names(names):
    """[(name in small letters, process number, how many threads)] of the running programs with one of these names"""
    if sys.platform != "win32":
        return []
    names, out = {n.lower() for n in names}, []
    snap = _k.CreateToolhelp32Snapshot(2, 0)      # TH32CS_SNAPPROCESS
    try:
        e = Entry(size=ctypes.sizeof(Entry))
        ok = _k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            name = e.exe.lower()
            if name in names:
                out.append((name, e.pid, e.threads))
            ok = _k.Process32NextW(snap, ctypes.byref(e))
    finally:
        _k.CloseHandle(snap)
    return out


def _alive(programs):
    """An exited game can hang around with its last thread stuck in a driver: that one is skipped."""
    return {name: pid for name, pid, threads in programs if threads > 1}


def find_processes(names):
    """{name in small letters: the id of a running program with it}, for those of these names that are running"""
    return _alive(_with_names(names))


def find_process(names):
    """The id of a running program with one of these names (None if there is none)."""
    return next(iter(find_processes(names).values()), None)


def _numbers():
    """The numbers of all processes, in the order they were started in; None if Windows doesn't tell."""
    if sys.platform != "win32":
        return None
    room, got = (ctypes.c_uint32 * 8192)(), ctypes.c_uint32()
    if not _k.K32EnumProcesses(room, ctypes.sizeof(room), ctypes.byref(got)) or got.value >= ctypes.sizeof(room):
        return None
    return ctypes.string_at(room, got.value)


class Lookout:
    """find_processes(), again and again: reading all their names takes a hundred times as long as asking for their
    numbers. While those are the same, no program has been started or ended, and what was found is still right."""

    EVERY = 10.0                                  # seconds after which the names are read all the same

    def __init__(self, names):
        self.names, self.numbers, self.found, self.read = names, None, {}, 0.0

    def __call__(self):
        numbers, now = _numbers(), time.monotonic()
        if numbers is None or numbers != self.numbers or now - self.read >= self.EVERY:
            programs = _with_names(self.names)
            self.found, self.read = _alive(programs), now
            # (one that has only just been started may not have its second thread yet: then they are read again next time)
            self.numbers = numbers if all(threads > 1 for _, _, threads in programs) else None
        return self.found
