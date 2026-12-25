"""Rebuilds data/ if the games have new texts. GitHub runs it twice a day (.github/workflows/texts.yml).

The sources have a new version up to two days before players get it. The games are updated on Wednesdays at
about 3:00 UTC, so a version is taken from the first Wednesday after it came: nothing is shown here before the
game itself shows it.

    python tools/new_texts.py           versions that players have
    python tools/new_texts.py --now     the newest one in any case
"""
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
INDEX = os.path.join(HERE, "..", "data", "index.json")
SOURCES = {
    "genshin": ("https://github.com/DimbreathBot/AnimeGameData", (
        "/BinOutput/Voice/Items/*", "/ExcelBinOutput/AvatarExcelConfigData.json",
        "/ExcelBinOutput/FettersExcelConfigData.json", "/ExcelBinOutput/ManualTextMapConfigData.json",
        "/ExcelBinOutput/ReminderExcelConfigData.json", "/TextMap/*")),
    "starrail": ("https://github.com/DimbreathBot/TurnBasedGameData", (
        "/ExcelOutput/AvatarConfig.json", "/ExcelOutput/AvatarConfigLD.json", "/ExcelOutput/VoiceAtlas.json",
        "/ExcelOutput/VoiceConfig.json", "/TextMap/TextMap[A-Z][A-Z].json", "/TextMap/TextMapCH[ST].json",
        "/TextMap/TextMap[A-Z][A-Z]_[0-9].json")),
}


def git(folder, *args, **more):
    return subprocess.run(["git", "-C", folder, *args], check=True, text=True, stdout=subprocess.PIPE, **more).stdout


def version(name):
    m = re.search(r"\d+\.\d+\.\d+", name)
    return m[0] if m else ""


def numbers(v):
    return [int(x) for x in v.split(".")] if v else []


def out_from(came):
    """When players get a version that came into the sources at that time."""
    day = came.astimezone(datetime.timezone.utc)
    wednesday = day.replace(hour=6, minute=0, second=0) + datetime.timedelta(days=(2 - day.weekday()) % 7)
    return wednesday if wednesday >= day else wednesday + datetime.timedelta(days=7)


def newest(log, now=None):
    """log: [(commit, date, name)], newest first -> (the newest commit whose version players have at that time
    (now=None: the newest at all), its version), or (None, "")"""
    came = {}                                             # version -> when it was first there
    for _, date, name in log:
        if version(name):
            came[version(name)] = datetime.datetime.fromisoformat(date)
    for commit, _, name in log:
        v = version(name)
        if v and (now is None or now >= out_from(came[v])):
            return commit, v
    return None, ""


def main(now=False):
    with open(INDEX, encoding="utf-8") as fh:
        index = json.load(fh)
    built = {}
    for game, (url, files) in SOURCES.items():
        if game not in index:                             # not in the program yet: build_voices.py makes its first
            continue
        with tempfile.TemporaryDirectory() as folder:
            git(".", "clone", "-q", "--no-checkout", "--single-branch", "--filter=tree:0", url, folder)
            log = [x.split("\t", 2) for x in git(folder, "log", "-80", "--format=%H%x09%cI%x09%s").splitlines()]
            commit, v = newest(log, None if now else datetime.datetime.now(datetime.timezone.utc))
            have = index[game]
            print(f"{game}: here {have.get('version')}; the newest there {log[0][2]}, the one to take {v} {commit}", flush=True)
            if commit in (None, have.get("source")) or numbers(v) < numbers(have.get("version", "")):
                continue
            git(folder, "sparse-checkout", "set", "--no-cone", *files)
            git(folder, "checkout", "-q", commit)
            subprocess.run([sys.executable, os.path.join(HERE, "build_voices.py"), folder, "all"], check=True)
            if game == "starrail":                        # ...and the lines that no list of the game has
                subprocess.run([sys.executable, os.path.join(HERE, "add_short.py"), os.path.join(HERE, "..", "data", game)],
                               check=True)
            built[game] = commit
    if built:
        import make_index

        make_index.main(sources=built)


if __name__ == "__main__":
    main("--now" in sys.argv)
