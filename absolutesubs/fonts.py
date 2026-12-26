"""The font of the subtitles: the game's own, read from its folder; a Windows one if that is missing."""
import functools
import os
import sys

from PIL import ImageFont

WINDOWS = {"JP": "YuGothB.ttc", "KR": "malgunbd.ttf", "CHS": "msyhbd.ttc", "CHT": "msjhbd.ttc", "TH": "LeelaUIb.ttf"}
# For the program's own windows: what Windows itself uses in these languages, as Segoe UI hasn't got their letters
FAMILY = {"JP": "Yu Gothic UI", "KR": "Malgun Gothic", "CHS": "Microsoft YaHei UI", "CHT": "Microsoft JhengHei UI",
          "TH": "Leelawadee UI"}


def find_font(cfg, exe, language="EN"):
    """exe: the running game's file."""
    chosen = cfg.get("font_file") or ""
    if chosen and os.path.exists(chosen):
        return chosen
    if exe:
        base, name = os.path.split(exe)
        folder = os.path.join(base, os.path.splitext(name)[0] + "_Data", "StreamingAssets", "MiHoYoSDKRes",
                              "HttpServerResources", "font")
        # the letters of both are the same; the Chinese characters differ from the Japanese
        for f in ("ja-jp.ttf", "zh-cn.ttf") if language == "JP" else ("zh-cn.ttf", "ja-jp.ttf"):
            if os.path.exists(os.path.join(folder, f)):
                return os.path.join(folder, f)
    fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    for f in (WINDOWS.get(language, "seguisb.ttf"), "seguisb.ttf", "segoeuib.ttf", "arialbd.ttf"):
        if os.path.exists(os.path.join(fonts, f)):
            return os.path.join(fonts, f)
    return None


def of_size(path, size):
    """The font, with Pillow's plain engine: we place the letters one by one, and the other one, which not every computer
    has, would give a Thai mark by itself a dotted circle to stand on.
    On Windows Pillow can't open a file whose path has letters that aren't English: it reads all of it, for every size
    twice, and the games' fonts have 12 MB. From inside their folder their name is enough."""
    def load(name):
        return ImageFont.truetype(name, size, layout_engine=ImageFont.Layout.BASIC)

    folder, name = os.path.split(os.path.abspath(path))
    if sys.platform != "win32" or path.isascii() or not name.isascii():
        return load(path)
    try:
        here = os.getcwd()
        os.chdir(folder)
    except OSError:
        return load(path)
    try:
        return load(name)
    finally:
        try:
            os.chdir(here)
        except OSError:                  # it is gone: nothing of ours needs it
            pass


@functools.cache
def has_letters(font, text):
    """Whether the font (its file) has all of these: one that it hasn't got looks like one that no font has."""
    try:
        f = ImageFont.truetype(font, 20)
    except OSError:
        return False
    missing = bytes(f.getmask("\uffff"))
    return all(bytes(f.getmask(c)) != missing for c in set(text) if not c.isspace())
