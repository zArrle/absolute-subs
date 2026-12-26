# PyInstaller: a folder with the program and everything it needs.  python -m PyInstaller installer/absolute-subs.spec
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
VERSION = re.search(r'"(.+)"', open(os.path.join(ROOT, "absolutesubs", "__init__.py")).read())[1]
numbers = tuple(int(x) for x in re.findall(r"\d+", VERSION)[:3]) + (0,)

from PyInstaller.utils.hooks import copy_metadata  # noqa: E402
from PyInstaller.utils.win32.versioninfo import (  # noqa: E402
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

about = VSVersionInfo(ffi=FixedFileInfo(filevers=numbers, prodvers=numbers), kids=[
    StringFileInfo([StringTable("040904B0", [
        StringStruct("FileDescription", "Absolute Subs"), StringStruct("ProductName", "Absolute Subs"),
        StringStruct("FileVersion", VERSION), StringStruct("ProductVersion", VERSION),
        StringStruct("LegalCopyright", "github.com/zArrle/absolute-subs, MIT licence"),
        StringStruct("OriginalFilename", "Absolute Subs.exe")])]),
    VarFileInfo([VarStruct("Translation", [1033, 1200])])])

# the licences of what is packed in with it (see THIRD_PARTY.md)
licences = [(os.path.join(sys.base_prefix, "LICENSE.txt"), "licenses/Python")]
for package in ("numpy", "pillow", "PyAudioWPatch"):
    licences += copy_metadata(package)

a = Analysis(
    [os.path.join(ROOT, "Absolute Subs.pyw")], pathex=[ROOT],
    binaries=[(os.path.join(ROOT, "absolutesubs", "native", "hoyovoice4.dll"), "absolutesubs/native")],
    datas=[(os.path.join(ROOT, "data", "index.json"), "data"),
           (os.path.join(ROOT, "data", "genshin"), "data/genshin"),
           (os.path.join(ROOT, "data", "starrail"), "data/starrail"),
           (os.path.join(ROOT, "absolutesubs", "icon.ico"), "absolutesubs"),
           (os.path.join(ROOT, "LICENSE"), "."), (os.path.join(ROOT, "THIRD_PARTY.md"), ".")] + licences,
    hiddenimports=["pyaudiowpatch", "PIL._tkinter_finder"],
    excludes=["scipy", "matplotlib", "IPython", "pytest", "setuptools", "pip", "numpy.f2py", "numpy.testing",
              "PIL.AvifImagePlugin", "PIL.WebPImagePlugin"])
# (what these two do is for programs that look for their own source; they bring zip files and their relatives into each
# process, and the icon beside the clock is there all day)
a.scripts = [s for s in a.scripts if s[0] not in ("pyi_rth_inspect", "pyi_rth_pkgutil")]
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="Absolute Subs", console=False, upx=False,
          icon=os.path.join(ROOT, "absolutesubs", "icon.ico"), version=about)
COLLECT(exe, a.binaries, a.datas, name="Absolute Subs", upx=False)
