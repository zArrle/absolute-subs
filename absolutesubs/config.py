"""Settings, and where things are.

config.json holds only what the user has changed. It lies beside the program if there is one there (a copy
run from its source), otherwise in %LOCALAPPDATA%\\Absolute Subs with everything else the program writes. The version
that isn't installed (portable.txt lies beside it) keeps all of that in its own folder.
"""
import glob
import json
import os
import sys
import time

FROZEN = getattr(sys, "frozen", False)
PROGRAM = os.path.abspath(getattr(sys, "_MEIPASS", None) or os.path.join(os.path.dirname(__file__), ".."))
PORTABLE = FROZEN and os.path.exists(os.path.join(os.path.dirname(sys.executable), "portable.txt"))


def _user_folder():
    if PORTABLE:
        return os.path.join(os.path.dirname(sys.executable), "Settings")
    if not FROZEN and os.path.exists(os.path.join(PROGRAM, "config.json")):
        return PROGRAM
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "Absolute Subs")


USER = _user_folder()
FILE = os.path.join(USER, "config.json")
LOG = os.path.join(USER, "absolute-subs.log")


def log_of(game):
    """Each game has a log of its own: both may be open at once."""
    return os.path.join(USER, f"absolute-subs {game}.log") if game else LOG


def newest_log():
    """The log written last, or None."""
    logs = [f for f in glob.glob(os.path.join(glob.escape(USER), "absolute-subs*.log")) if not f.endswith(".old.log")]
    return max(logs, key=os.path.getmtime, default=None)

DEFAULTS = {
    # in the settings window
    "window_language": "",        # of the program's own windows: EN, RU, JP...; empty = the one of Windows
    "text_language": "",          # of the subtitles; empty = the one the game is set to
    "show_speaker": True,         # the character's name above the text
    "text_scale": 1.0,            # 1.0 = the size of the game's own subtitles
    "nickname": "",               # what the characters call you; empty = Traveler, Trailblazer
    "background": False,          # a dark strip behind the words (the games have none), in each game as chosen there
    "ordinary_enemies": True,     # what ordinary enemies shout (Genshin); bosses are always shown
    "in_recordings": False,       # recordings, streams and screenshots show the subtitles too
    # only here
    "linger_after_speech": 1.0,   # seconds a subtitle stays after the character stops talking
    "reading_cps": 17,            # ...but always long enough to read at this speed (characters a second)
    "min_seconds": 1.5,           # ...and never shorter than this (a new line replaces it at once)
    "max_lines": 1,               # how many characters' lines are shown at a time (the games show one)
    "avoid_game_subtitles": True,  # hide ours while the game shows its own
    "voice_language": "",         # empty = the one set in the game: Japanese, English, Chinese, Korean
    "font_file": "",              # empty = the game's own font
    "fade_ms": 180,               # how long a subtitle takes to go; it comes in a third of the time
    "off_key": "Alt+H",           # subtitles off and on again, while the game runs; "" = none. (Not a key by itself, like F8:
                                  # the games may run as administrator, and Windows tells us only of combinations then, unless we
                                  # do, too. And not Ctrl: both games take it for walking or running)
    "screenshot_key": "",         # e.g. "Ctrl+Alt+P": a picture of the game with the subtitles, in Pictures\Absolute Subs
    "tune_keys": "",              # e.g. "Ctrl+Alt+PageDown,Ctrl+Alt+PageUp": subtitles go sooner / stay longer
    "audio_device": "",           # part of a sound device's name: listen to all of it instead of the game alone
    "update_texts": True,         # fetch the texts of a new game version
    "keep_sound_minutes": 0,      # keep the game's last sound in learned\last-sound-<game>.wav, to look into mistakes
    "print_debug": True,          # write every line that was heard into the log
    "games": {},                  # what is different in one of them: {"starrail": {"background": true, "text_scale": 1.2}}
}


def _patiently(do):
    """The settings window writes the file while the subtitles read it: Windows lets only one of them."""
    for left in range(20, -1, -1):
        try:
            return do()
        except PermissionError:
            if not left:
                raise
            time.sleep(0.02)


def _read():
    with open(FILE, encoding="utf-8-sig") as fh:         # (an editor may have put a mark of its own in front)
        return json.load(fh)


def of(cfg, game):
    """The settings as they are in this game."""
    own = cfg["games"].get(game) if isinstance(cfg.get("games"), dict) else None
    return dict(cfg, **own) if isinstance(own, dict) else dict(cfg)


def change(cfg, game, changes):
    """Put changed settings into cfg; game: for this game alone, or None"""
    if game:
        games = cfg["games"] = dict(cfg["games"]) if isinstance(cfg.get("games"), dict) else {}
        games[game] = dict(games[game] if isinstance(games.get(game), dict) else {}, **changes)
    else:
        cfg.update(changes)


def load(game=None):
    """game: with what was chosen for this game alone"""
    cfg = dict(DEFAULTS)
    try:
        cfg.update(_patiently(_read))
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        print(f"   (config.json can't be read, so the settings are the usual ones: {e})")
    return of(cfg, game) if game else cfg


def save(game=None, **changes):
    """Write changed settings (game: for this game alone); those already in the file stay."""
    try:
        data = _patiently(_read)
    except (OSError, ValueError):
        data = {}
    change(data, game, changes)
    os.makedirs(USER, exist_ok=True)
    with open(FILE + ".new", "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    _patiently(lambda: os.replace(FILE + ".new", FILE))


def changed_at():
    try:
        return os.stat(FILE).st_mtime_ns
    except OSError:
        return 0
