"""Start with Windows, and starting our own processes."""
import os
import subprocess
import sys

from . import config

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "Absolute Subs"


def command(*args):
    """What starts this program with these arguments."""
    if config.FROZEN:
        return [sys.executable, *args]
    windowless = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return [windowless if os.path.exists(windowless) else sys.executable,
            os.path.join(config.PROGRAM, "Absolute Subs.pyw"), *args]


def start(*args):
    return subprocess.Popen(command(*args), close_fds=True, cwd=config.PROGRAM)


def with_windows():
    """Does it start with Windows?"""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as k:
            return bool(winreg.QueryValueEx(k, NAME)[0])
    except OSError:
        return False


def set_with_windows(on):
    import winreg

    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(command("--tray")))
        else:
            try:
                winreg.DeleteValue(k, NAME)
            except FileNotFoundError:
                pass
