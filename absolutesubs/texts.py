"""The lines and their texts: those that came with the program, and newer ones fetched since.

After a game update the project's repository gets new texts by itself (see .github/workflows/texts.yml).
data/index.json there says what is current; only the files needed are fetched, checked against it, and put
into the user's folder. They are plain lists of texts: nothing in them can run.
"""
import gzip
import json
import os
import time

from . import __version__, config

REPO = "zArrle/absolute-subs"
PAGE = f"https://github.com/{REPO}"
HOMES = [f"https://raw.githubusercontent.com/{REPO}/main/data/",
         f"https://cdn.jsdelivr.net/gh/{REPO}@main/data/"]        # its public copy, where GitHub can't be reached (China)
MOST = 8 << 20                    # no file of ours is nearly as big
EVERY = 8 * 3600                  # seconds between looks for newer texts
FORMAT = 1                        # of the files; a program that can't read newer ones leaves them alone


def _file(folder, name):
    """As it comes with the program (unpacked: see installer/absolute-subs.spec), or packed as in the repository."""
    plain = os.path.join(folder, f"{name}.json")
    return plain if os.path.exists(plain) else plain + ".gz"


def has(folder, name):
    return os.path.exists(_file(folder, name))


def read(folder, name):
    """One of the files of a game's texts: "lines", or a language."""
    path = _file(folder, name)
    with (gzip.open if path.endswith(".gz") else open)(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def _index(folder):
    try:
        with open(os.path.join(folder, "index.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _newest(game, language):
    """(folder, what data/index.json says of it) of the newest texts here in that language"""
    own, fetched = os.path.join(config.PROGRAM, "data"), os.path.join(config.USER, "texts", game)
    a, b = _index(own).get(game, {}), _index(fetched).get(game, {})
    if b.get("made", "") > a.get("made", "") and all(
            has(fetched, f) for f in ("lines", "EN", language)):
        return fetched, b
    return os.path.join(own, game), a


def folder(game, language="EN"):
    return _newest(game, language)[0]


def _fetch(name, seconds):
    """From the first address that answers; from then on that one is asked first."""
    import urllib.request                 # (only now: it brings much with it, and is needed a few times a day at most)

    for left in range(len(HOMES) - 1, -1, -1):
        request = urllib.request.Request(HOMES[0] + name, headers={"User-Agent": f"Absolute-Subs/{__version__}"})
        try:
            with urllib.request.urlopen(request, timeout=seconds) as r:
                data = r.read(MOST + 1)
        except OSError:
            HOMES.append(HOMES.pop(0))
            if not left:
                raise
            continue
        if len(data) > MOST:
            raise ValueError(f"{name} is too big")
        return data


def update(game, language="EN", fetch=None):
    """Fetch newer texts of a game if there are any. Returns the game's version they are for, or None."""
    import hashlib
    import shutil

    fetch = fetch or _fetch
    index = json.loads(fetch("index.json", 5))
    _note_program(str(index.get("program") or ""))
    new = index.get(game) or {}
    files = new.get("files", {})
    wanted = [f for f in dict.fromkeys(("lines", "EN", language)) if f in files]
    if new.get("format") != FORMAT or "lines" not in files or new.get("made", "") <= _newest(game, language)[1].get("made", ""):
        return None
    final = os.path.join(config.USER, "texts", game)
    fresh = final + ".new"
    shutil.rmtree(fresh, ignore_errors=True)
    os.makedirs(fresh)
    try:
        for f in wanted:
            data = fetch(f"{game}/{f}.json.gz", 20)
            if hashlib.sha256(data).hexdigest() != files[f]:
                raise ValueError(f"{game}/{f} arrived damaged")
            with open(os.path.join(fresh, f"{f}.json.gz"), "wb") as fh:
                fh.write(data)
        with open(os.path.join(fresh, "index.json"), "w", encoding="utf-8") as fh:
            json.dump({game: new}, fh)
        shutil.rmtree(final, ignore_errors=True)
        os.replace(fresh, final)
    finally:
        shutil.rmtree(fresh, ignore_errors=True)
    return new.get("version") or "?"


def _numbers(version):
    try:
        return [int(x) for x in version.split(".")]
    except ValueError:
        return []


def _note_program(version):
    """Remember the version of the program that is out, for the settings window and the icon's menu."""
    path = os.path.join(config.USER, "texts", "program")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(version)


def newer_program():
    """The version of the program that is out, if it is newer than this one."""
    try:
        with open(os.path.join(config.USER, "texts", "program"), encoding="utf-8") as fh:
            version = fh.read(20).strip()
    except (OSError, ValueError):
        return None
    return version if _numbers(version) > _numbers(__version__) else None


def refresh(game, language="EN"):
    """update(), a few times a day at most; without a connection the texts we have will do."""
    mark = os.path.join(config.USER, "texts", f"looked-{game}-{language}")
    try:
        if 0 <= time.time() - os.path.getmtime(mark) < EVERY:
            return
    except OSError:
        pass
    try:
        version = update(game, language)
        if version:
            print(f"New texts, of version {version}")
        os.makedirs(os.path.dirname(mark), exist_ok=True)
        with open(mark, "w"):
            pass
    except Exception as e:                               # whatever arrives there: the subtitles must go on
        print(f"   (no news about the texts: {e!r})")
