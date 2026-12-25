"""A pretend game folder: made-up characters whose "voices" are noises made here, in packages laid out like
those of the real games. Nothing in it comes from a game.

    python tests/fake_game.py <folder> <a program to be the game's> <where its texts go> [starrail]
"""
import gzip
import io
import json
import os
import shutil
import struct
import sys
import wave

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from absolutesubs.native import file_id  # noqa: E402
from absolutesubs.voices import FALLS, FIELD, LONG, fnv32  # noqa: E402

RATE = 48000
PEOPLE = ("Amber Fox", "Blue Heron", "Clay Badger", "Dusty Owl", "")       # the last one is the player
TITLES = (("Skill", FIELD), ("Burst", FIELD), ("Chat", FIELD | LONG), ("Fallen", FIELD | FALLS), ("About me", 0))


def speech(seed, seconds):
    """Something like a voice: a buzzing tone through changing filters, in syllables. 48 kHz."""
    rng = np.random.default_rng(seed)
    n = int(seconds * RATE)
    out, t = np.zeros(n), int(0.02 * RATE)
    pitch = rng.uniform(110, 260)
    while t < n - RATE // 10:
        k = min(n - t, int(rng.uniform(0.09, 0.22) * RATE))
        f = pitch * rng.uniform(0.85, 1.2) * (1 + rng.uniform(-0.15, 0.15) * np.arange(k) / k)
        phase, part = 2 * np.pi * np.cumsum(f) / RATE, np.zeros(k)
        peaks = rng.uniform((250, 900, 2200), (900, 2300, 3600))
        for h in range(1, 40):
            loud = sum(np.exp(-((h * f.mean() - p) / (90 + 0.09 * p)) ** 2) for p in peaks) + 0.02
            part += loud * np.sin(h * phase + rng.uniform(0, 6.28))
        part += rng.standard_normal(k) * 0.05
        out[t:t + k] += part * np.sin(np.pi * np.arange(k) / k) ** 0.6 * rng.uniform(0.5, 1.0)
        t += k + int(rng.choice((0.0, 0.0, 0.03, 0.12)) * RATE)
    return (out / np.abs(out).max() * 0.6).astype(np.float32)


def wav(x):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    return b.getvalue()


def adpcm(x, size=128):
    """The same as wav(), 4 bits for a sample, the way Genshin keeps what enemies say (see csrc/wem.c)."""
    x = np.concatenate([x, np.zeros(-len(x) % (2 * size - 8))]) * 32767
    out, begins = bytearray(), (0, 1, 2, 3, 5, 7, 10, 14)
    steps = [begins] + [[v << k for v in (1, 3, 5, 7, 10, 14, 20, 28)] for k in range(11)]
    more, step = (-1, 0, 0, 0, 1, 1, 2, 2), 0
    for at in range(0, len(x), 2 * size - 8):
        part = [int(v) for v in x[at:at + 2 * size - 8]]
        a, b = part[:2]
        out += struct.pack("<2hB", a, b, step)
        signs = []
        for want in part[2:]:
            off = want - (2 * b - a)
            m = min(range(8), key=lambda i: abs(steps[step][i] - abs(off)))
            by = steps[step][m] if off >= 0 else -steps[step][m]
            a, b = b, max(-32768, min(32767, 2 * b - a + by))
            signs.append(m + 8 if off >= 0 else 7 - m)
            step = max(0, min(11, step + more[m]))
        out += bytes(lo | hi << 4 for lo, hi in zip(signs[::2], signs[1::2]))
    head = struct.pack("<2H2I2H", 0x8311, 1, RATE, RATE // 2, size, 4)
    parts = b"fmt " + struct.pack("<I", len(head)) + head + b"data" + struct.pack("<I", len(out)) + bytes(out)
    return b"RIFF" + struct.pack("<I", 4 + len(parts)) + b"WAVE" + parts


def package(banks=(), files=(), languages=()):
    """The bytes of a package: [(number, bytes, and the number of its language if it has one)] of sound banks, and of
    single files; languages: their names, the first one has the number 1."""
    names, ids = b"", struct.pack("<I", len(languages))
    for n, name in enumerate(languages, 1):
        ids += struct.pack("<2I", 4 + 8 * len(languages) + len(names), n)
        names += name.encode("utf-16-le") + b"\0\0"
    tables = [ids + names + b"\0" * 12]
    at = 28 + len(tables[0]) + (4 + 20 * len(banks)) + 4 + (4 + 24 * len(files))
    body = b""
    for entry, things in (("<I4I", banks), (None, ()), ("<Q4I", files)):
        rows = struct.pack("<I", len(things))
        for number, data, *language in things:
            rows += struct.pack(entry, number, 1, len(data), at + len(body), *(language or [0]))
            body += data
        tables.append(rows)
    return struct.pack("<4s6I", b"AKPK", at - 8, 1, *(len(t) for t in tables)) + b"".join(tables) + body


def bank(sounds=(), objects=()):
    """[(number, wav)] and [(kind, number, body)] -> the bytes of a sound bank."""
    index, data = b"", b""
    for number, x in sounds:
        index += struct.pack("<3I", number, len(data), len(x))
        data += x
    tree = struct.pack("<I", len(objects)) + b"".join(
        struct.pack("<BII", kind, 4 + len(body), number) + body for kind, number, body in objects)
    parts = [(b"BKHD", struct.pack("<2I", 135, 1) + b"\0" * 16)] + ([(b"DIDX", index), (b"DATA", data)] if sounds else [])
    return b"".join(tag + struct.pack("<I", len(x)) + x for tag, x in parts + [(b"HIRC", tree)])


def under(parent):
    """The beginning of an object that lies in the container `parent`."""
    return struct.pack("<BBBII", 0, 0, 0, 0, parent) + b"\0" * 8


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def texts(folder, game, rows):
    """data/<game> for the made-up lines."""
    write(os.path.join(folder, "lines.json.gz"), gzip.compress(json.dumps(
        {"game": game, "version": "1.0.0", "players": [len(PEOPLE) - 1], "lines": rows}).encode()))
    for lang, say in (("EN", "{} says {}. This is line number {}."), ("RU", "{}: «{}». Это фраза номер {}.")):
        write(os.path.join(folder, f"{lang}.json.gz"), gzip.compress(json.dumps(
            {"player": "Traveler" if lang == "EN" else "Путешественник", "speakers": PEOPLE, "speaker": {},
             "text": [say.format(PEOPLE[w] or "{NICKNAME}", t.lower(), i) for i, (_, w, _, t) in enumerate(rows)]}).encode()))


def lines(name):
    """[(sound, whose, kind, title)] and its noise"""
    rows, sounds = [], []
    for who in range(len(PEOPLE)):
        for t, (title, kind) in enumerate(TITLES):
            for k in range(3 if title in ("Skill", "Burst") else 1):
                n = len(rows)
                rows.append((name(who, t, k), who, kind, title))
                sounds.append(speech(n, 4.0 if kind & LONG else 1.1 + (n % 4) * 0.35))
    return rows, sounds


def genshin(root):
    """-> (the game's file, its texts, [noise of each line at 48 kHz])"""
    rows, sounds = lines(lambda who, t, k: f"VO_test\\VO_{who}\\vo_{who}_{t}_{k:02d}.wem")
    n = next(i for i, r in enumerate(rows) if r[1] == 3)
    rows[n] = ("#777",) + rows[n][1:3] + ("Boss",)            # what enemies say: in the sound banks, for every language
    write(os.path.join(root, "GenshinImpact.exe"), b"MZ")
    files = [(file_id(f"Japanese\\{r[0]}"), wav(x)) for r, x in zip(rows, sounds) if r[0] != "#777"]
    base = os.path.join(root, "GenshinImpact_Data")
    plays = [(2, 777, struct.pack("<IBIIB", 0, 0, 4000, 0, 0) + under(1))]
    write(os.path.join(base, "StreamingAssets", "AudioAssets", "Banks0.pck"), package(
        [(5, bank([(4000, wav(sounds[n][::-1]))], plays), 1), (5, bank([(4000, adpcm(sounds[n]))], plays), 2)],
        languages=("english(us)", "japanese")))
    write(os.path.join(base, "StreamingAssets", "AudioAssets", "Japanese", "External0.pck"), package(files=files[::2]))
    write(os.path.join(base, "Persistent", "AudioAssets", "Japanese", "External1.pck"), package(files=files[1::2]))
    texts(os.path.join(root, "data"), "genshin", rows)
    return os.path.join(root, "GenshinImpact.exe"), os.path.join(root, "data"), sounds


def star_rail(root, more=()):
    """more: [(an event the game's list doesn't have, its sound)]"""
    where = {"Chat": "_addtoteam", "Fallen": "_maze"}                   # where a team is put together, in the world
    rows, sounds = lines(lambda who, t, k: f"archive_{who}_{t}" if not TITLES[t][1] else
                         f"Ev_archive_vo{where.get(TITLES[t][0], '')}_{who}_{t}_{k:02d}")
    n = next(i for i, r in enumerate(rows) if r[0].startswith("Ev_"))
    rows[n] = (f"#{3000 + n} ev_vo_short",) + rows[n][1:]               # known only by the number of its object...
    m = next(i for i, r in enumerate(rows) if r[0].startswith("Ev_"))   # ...and a second recording of this event
    write(os.path.join(root, "StarRail.exe"), b"MZ")
    windows = [os.path.join(root, "StarRail_Data", part, "Audio", "AudioPackage", "Windows")
               for part in ("StreamingAssets", "Persistent")]
    events, voices, media, files = [], [], [], []
    for i, (r, x) in enumerate(zip(rows, sounds)):
        if not r[0].startswith(("Ev_", "#")):
            files.append((file_id(f"Japanese/voice/{r[0]}.wem"), wav(x)))
            continue
        # event -> action -> container -> sound -> file
        events += [(4, fnv32(r[0].replace("#", "x")), struct.pack("<BI", 1, 1000 + i)),
                   (3, 1000 + i, struct.pack("<HI", 0x0403, 2000 + i))]
        voices += [(5, 2000 + i, under(1)), (2, 3000 + i, struct.pack("<IBIIB", 0, 0, 4000 + i, 0, 0) + under(2000 + (m if i == n else i)))]
        media.append((4000 + i, wav(x)))
    for i, (event, x) in enumerate(more, 500):
        events += [(4, fnv32(event), struct.pack("<BI", 1, 1000 + i)), (3, 1000 + i, struct.pack("<HI", 0x0403, 2000 + i))]
        voices += [(5, 2000 + i, under(1)), (2, 3000 + i, struct.pack("<IBIIB", 0, 0, 4000 + i, 0, 0) + under(2000 + i))]
        media.append((4000 + i, wav(x)))
    write(os.path.join(windows[0], "Banks0.pck"), package([(1, bank(objects=events))]))
    write(os.path.join(windows[1], "Japanese", "VoBanks0.pck"), package([(2, bank(media, voices))]))
    write(os.path.join(windows[1], "Japanese", "External0.pck"), package(files=files))
    write(os.path.join(windows[1], "AudioLangRedord.txt"), b'{"AudioLang":"Japanese"}')
    texts(os.path.join(root, "data"), "starrail", rows)
    return os.path.join(root, "StarRail.exe"), os.path.join(root, "data"), sounds


def main(root, program, data, game="genshin"):
    """The folder with a program that can be started, and its texts where Absolute Subs takes newer ones from.
    -> the same as genshin() and star_rail()"""
    exe, made, sounds = (star_rail if game == "starrail" else genshin)(root)
    shutil.copy(program, exe)
    shutil.rmtree(data, ignore_errors=True)
    shutil.copytree(made, data)
    with open(os.path.join(data, "index.json"), "w", encoding="utf-8") as fh:
        json.dump({game: {"format": 1, "version": "1.0.0", "made": "2999-01-01T00:00:00Z", "files": {}}}, fh)
    return exe, made, sounds


if __name__ == "__main__":
    main(*sys.argv[1:5])
