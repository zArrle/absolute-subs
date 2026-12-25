"""The font of the subtitles: the game's own, read from its folder; a Windows one if that is missing."""
import functools
import os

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


@functools.cache
def has_letters(font, text):
    """Whether the font (its file) has all of these: one that it hasn't got looks like one that no font has."""
    try:
        f = ImageFont.truetype(font, 20)
    except OSError:
        return False
    missing = bytes(f.getmask("\uffff"))
    return all(bytes(f.getmask(c)) != missing for c in set(text) if not c.isspace())
