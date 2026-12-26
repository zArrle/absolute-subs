"""The voice files in the game's own folder, and which line each of them is.

The games keep their voices in packages (*.pck) for every voice language. A sound in them has no name, only
a number made from its name; data/<game>/lines.json.gz knows the names. Files are only read, and opened so
that the game can still replace or delete them.
"""
import copy
import glob
import gzip
import json
import mmap
import os
import re
import struct
import sys
import threading
import zlib

from .native import file_id, voice

FIELD, LONG, FALLS, JAPANESE = 1, 2, 4, 8      # the kinds of lines in data/<game>/lines.json.gz (see tools/build_voices.py)


def open_shared(path):
    """Open for reading without standing in the way of a game that wants to replace the file."""
    if sys.platform != "win32":
        return open(path, "rb")
    import ctypes
    import msvcrt
    from ctypes import wintypes as wt

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID, wt.DWORD, wt.DWORD, wt.HANDLE]
    k.CreateFileW.restype = wt.HANDLE
    handle = k.CreateFileW(path, 0x80000000, 1 | 2 | 4, None, 3, 0x80, None)   # read; share all; must exist
    if handle is None or handle == wt.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY), "rb")


def registry_value(keys, beginning):
    """The first value whose name begins like this under one of the keys of the current user, or None.
    (Unity adds a number to the names of its settings.)"""
    if sys.platform != "win32":
        return None
    import winreg

    for key in keys:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                for i in range(winreg.QueryInfoKey(k)[1]):
                    name, value, _ = winreg.EnumValue(k, i)
                    if name.startswith(beginning):
                        return value
        except OSError:
            continue
    return None


def package_tables(fh, language=None):
    """What lies in a package: {"bank" | "sound" | "file": [(number, where it begins, its size)]}; language: only what
    is for that one, as the package calls it"""
    head = fh.read(28)
    if len(head) < 28 or head[:4] != b"AKPK":
        return {}
    _, _, names, *sizes = struct.unpack("<6I", head[4:])
    names, out, mine = fh.read(names), {}, None
    if language:                                 # (its name is there with one byte a letter, or two)
        mine = {number for at, number in struct.iter_unpack("<2I", names[4:4 + 8 * int.from_bytes(names[:4], "little")])
                if names[at::2 if names[at + 1:at + 2] == b"\0" else 1].split(b"\0")[0] == language.encode()}
    for kind, size, entry in zip(("bank", "sound", "file"), sizes, ("<I4I", "<I4I", "<Q4I")):
        table, entry = fh.read(size), struct.Struct(entry)
        count = min(struct.unpack_from("<I", table)[0], (len(table) - 4) // entry.size) if len(table) >= 4 else 0
        out[kind] = [(number, start * max(1, block), length)
                     for number, block, length, start, of in entry.iter_unpack(table[4:4 + count * entry.size])
                     if mine is None or of in mine]
    return out


class GameVoices:
    """Lines with their text, and the sound of each."""

    LANGUAGES = {}                    # name of the voice language -> its folder
    PLAYER = ""
    OUTSIDE = None                    # names of sounds that aren't said in a battle (where that matters)
    LONG_FILE = None                  # a line whose file is larger is worth joining late, whatever it is
    LOUD = None                       # names of sounds whose beginning is drowned by what the character does
    TEAM = None                       # ...that are said where a team is put together
    PAGE = None                       # ...that are said in this or another menu
    IDLE = None                       # ...while somebody stands idle, in the world or on the page about them
    MINOR = None                      # the title of what ordinary enemies say
    BOSSES_FIRST = False              # the characters shout the same few words all the time, a boss says something new

    def __init__(self, exe, data_dir, text="EN", language=None, notes=None):
        """exe: the running game's file; data_dir: data/<game>; text, language: of the texts and the voices;
        notes: a file to keep the places of the sounds in, so that they are looked for once after a game update"""
        base, name = os.path.split(exe)
        self.data = os.path.join(base, os.path.splitext(name)[0] + "_Data")
        self.data_dir = data_dir
        db = self._load("lines")
        self.version, players = db.get("version", ""), set(db["players"])
        self.lines = [{"n": i, "file": sound, "who": who, "title": title, "field": bool(kind & FIELD),
                       "long": bool(kind & LONG), "falls": bool(kind & FALLS), "player": who in players,
                       "battle": bool(self.OUTSIDE and not self.OUTSIDE.search(sound)),
                       "loud": bool(self.LOUD and self.LOUD.search(sound)),
                       "team": bool(self.TEAM and self.TEAM.search(sound)),
                       "page": bool(self.PAGE and self.PAGE.search(sound)),
                       "idle": bool(self.IDLE and self.IDLE.search(sound)),
                       "foe": title in ("Boss", "Enemy"), "minor": title == self.MINOR,
                       "skip": later[0] if later else 0.0}          # seconds until its words begin
                      for i, (sound, who, kind, title, *later) in enumerate(db["lines"])]
        self.listed = len(self.lines)                       # (those after them are further recordings of the same)
        self.set_text(text or "EN")
        have = [x for x in self.LANGUAGES if self.packages(x)]
        wanted = language or self.chosen_language()
        self.language = wanted if wanted in have else have[0] if have else None
        if self.language is None:
            raise FileNotFoundError(f"no voice files in {self.data}")
        if self.language != "Japanese":                     # (measured on the Japanese recordings)
            for l in self.lines:
                l["skip"] = l["skip"] - 0.5 if l["skip"] >= 1.5 else 0.0
        self._local = threading.local()
        self.where = [None] * len(self.lines)               # line -> (package, place, size) of its sound
        if not self._noted(notes):
            self.find()
            self._note(notes)
        if self.language != "Japanese":                     # (what is only a shout in Japanese, or another word elsewhere)
            for i, (_, _, kind, *_) in enumerate(db["lines"]):
                if kind & JAPANESE:
                    self.where[i] = None
        for l, w in zip(self.lines, self.where):
            l["long"] = l["long"] or bool(w and self.LONG_FILE and w[2] > self.LONG_FILE)
        self.of = {}                                        # who -> their lines
        for i, l in enumerate(self.lines):
            self.of.setdefault(l["who"], []).append(i)

    def _load(self, name):
        with gzip.open(os.path.join(self.data_dir, f"{name}.json.gz"), "rt", encoding="utf-8") as fh:
            return json.load(fh)

    # ---------- the places noted last time ----------
    def _packages_now(self):
        """What the places depend on: the list of lines, and the packages as they are now."""
        names = zlib.crc32("\n".join(l["file"] for l in self.lines[:self.listed]).encode())
        files = [(p, os.stat(p)) for p in self.packages(self.language) + self.common()]
        return [self.language, names, [[p, s.st_size, s.st_mtime_ns] for p, s in files]]

    def _noted(self, notes):
        try:
            with open(notes, encoding="utf-8") as fh:
                old = json.load(fh)
            if old["of"] != self._packages_now():
                return False
            where = [w and (old["files"][w[0]], w[1], w[2]) for w in old["where"]]
            lines = self.lines + [copy.copy(self.lines[i]) for i in old["again"]]
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            return False
        if len(where) != len(lines):
            return False
        self.lines, self.where = lines, where
        return True

    def _note(self, notes):
        if not notes:
            return
        files = list(dict.fromkeys(w[0] for w in self.where if w))
        number = {p: i for i, p in enumerate(files)}
        try:
            os.makedirs(os.path.dirname(notes), exist_ok=True)
            with open(notes, "w", encoding="utf-8") as fh:
                json.dump({"of": self._packages_now(), "files": files, "again": [l["n"] for l in self.lines[self.listed:]],
                           "where": [w and (number[w[0]], w[1], w[2]) for w in self.where]}, fh)
        except OSError:
            pass

    def now(self):
        """What everything that is learned from the sounds depends on: the packages, which line is where in them, and of
        what kind it is."""
        kinds = [[v for k, v in l.items() if k not in ("text", "speaker", "alone")] for l in self.lines]
        return self._packages_now() + [zlib.crc32(json.dumps([kinds, self.where]).encode())]

    def set_text(self, language):
        """The texts in this language from now on (in English if there are none)."""
        try:
            words = self._load(language)
        except FileNotFoundError:
            language, words = "EN", self._load("EN")
        texts, said_by, names = words["text"], words.get("speaker", {}), words["speakers"]
        if len(texts) != self.listed:
            raise ValueError(f"{self.data_dir}: the texts in {language} don't belong to the lines")
        self.text_language = language
        self.player = words.get("player") or self.PLAYER     # what the player is called without a nickname
        self.names = [n or self.player for n in names]
        for l in self.lines:
            n = str(l["n"])
            l["text"], l["speaker"], l["alone"] = texts[l["n"]], said_by.get(n, names[l["who"]]), n not in said_by

    @classmethod
    def chosen_text(cls):
        """The language of the texts set in the game (EN, RU...), or None."""

    def chosen_language(self):
        """The voice language set in the game, or None."""

    def folders(self, language):
        """Where the packages of a voice language are; later updates last."""

    def packages(self, language):
        return [p for d in self.folders(language) for p in sorted(glob.glob(os.path.join(glob.escape(d), "*.pck")))]

    def common(self):
        """Packages that all voice languages share and find() needs."""
        return []

    def tables(self, paths):
        for path in paths:
            try:
                with open_shared(path) as fh:
                    yield path, package_tables(fh)
            except (OSError, struct.error):
                continue

    def find(self):
        """Fill self.where."""
        raise NotImplementedError

    @staticmethod
    def _parent(body):
        """The container an object lies in (the beginning of Wwise's NodeBaseParams, bank version 135)."""
        effects = body[1]
        return struct.unpack_from("<I", body, 2 + (1 + 7 * effects if effects else 0) + 1 + 4)[0]

    def _objects(self, paths, kinds, media=None, language=None):
        """(package, kind, number, body) of the objects in all sound banks of the packages; media: gets the
        place of every sound in them; language: only of the banks for that one."""
        for path in paths:
            try:
                with open_shared(path) as fh:
                    tables = package_tables(fh, language)
                    if not tables:
                        continue
                    if media is not None:
                        for number, at, size in tables["sound"]:
                            media[number] = (path, at, size)
                    with mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as m:
                        for _, at, size in sorted(tables["bank"], key=lambda t: t[1]):       # as they lie on the disk
                            yield from self._bank(path, m, at, min(len(m), at + size), kinds, media)
            except (OSError, ValueError, struct.error, IndexError):
                continue

    @staticmethod
    def _bank(path, m, p, end, kinds, media):
        index, base = b"", None
        while p + 8 <= end:
            tag, size = m[p:p + 4], int.from_bytes(m[p + 4:p + 8], "little")
            p += 8
            if tag == b"DIDX" and media is not None:
                index = m[p:p + size]
            elif tag == b"DATA":
                base = p
            elif tag == b"HIRC":
                b, q = m[p:p + size], 4
                for _ in range(int.from_bytes(b[:4], "little")):
                    kind, length = b[q], int.from_bytes(b[q + 1:q + 5], "little")
                    if kind in kinds:
                        yield path, kind, int.from_bytes(b[q + 5:q + 9], "little"), b[q + 9:q + 5 + length]
                    q += 5 + length
            p += size
        if base is not None:
            for number, off, size in struct.iter_unpack("<3I", index[:len(index) // 12 * 12]):
                if number not in media or media[number][2] < size:      # (a streamed sound's beginning is here too)
                    media[number] = (path, base + off, size)

    def __len__(self):
        return sum(w is not None for w in self.where)

    def read(self, i):
        """The bytes of a line's sound."""
        return self._bytes(*self.where[i])

    def _bytes(self, path, at, size):
        files = self._local.__dict__.setdefault("files", {})
        if path not in files:
            for fh in files.values():
                fh.close()
            files.clear()
            files[path] = open_shared(path)
        fh = files[path]
        fh.seek(at)
        return fh.read(size)

    def close(self):
        for fh in self._local.__dict__.pop("files", {}).values():
            fh.close()

    def in_order(self, which=None):
        """Line numbers in the order they lie on the disk."""
        which = range(len(self.lines)) if which is None else which
        return sorted((i for i in which if self.where[i]), key=lambda i: self.where[i][:2])


class GenshinVoices(GameVoices):
    LANGUAGES = {x: x for x in ("Japanese", "English(US)", "Chinese", "Korean")}
    PLAYER = "Traveler"
    TEAM = re.compile(r"\bVO_teamJoin\b|_suit_(?!.*_idle_)", re.I)      # (...or a costume is put on)
    MINOR, BOSSES_FIRST = "Enemy", True
    SETTING = {0: "Chinese", 1: "English(US)", 2: "Japanese", 3: "Korean"}     # as the game stores it
    TEXTS = (None, "EN", "CHS", "CHT", "FR", "DE", "ES", "PT", "RU", "JP", "KR", "TH", "VI", "ID", "TR", "IT")

    def folders(self, language):
        return [os.path.join(self.data, part, "AudioAssets", self.LANGUAGES[language])
                for part in ("StreamingAssets", "Persistent")]

    @staticmethod
    def _setting(name):
        value = registry_value((r"Software\miHoYo\Genshin Impact", r"Software\miHoYo\原神"), "GENERAL_DATA")
        m = re.search(rb'"%s"\s*:\s*(\d+)' % name.encode(), value or b"")
        return int(m[1]) if m else -1

    @classmethod
    def chosen_text(cls):
        n = cls._setting("deviceLanguageType")
        return cls.TEXTS[n] if 0 < n < len(cls.TEXTS) else None

    def chosen_language(self):
        return self.SETTING.get(self._setting("deviceVoiceLanguageType"))

    def common(self):
        return [p for part in ("StreamingAssets", "Persistent") for p in sorted(glob.glob(os.path.join(
            glob.escape(os.path.join(self.data, part, "AudioAssets")), "Banks*.pck")))]

    def find(self):
        """Most lines are files of their own. What enemies say is in the sound banks: "#" and the number of the object
        that plays it, the same in all languages."""
        language, numbers, objects = self.LANGUAGES[self.language], {}, {}
        for i, l in enumerate(self.lines):
            if l["file"].startswith("#"):
                objects[int(l["file"][1:].split()[0])] = i
            else:
                numbers[file_id(f"{language}\\{l['file']}")] = i
        media, sounds = {}, {}
        for _, _, number, body in self._objects(self.common() if objects else (), (2,), media, language.lower()):
            sounds[number] = struct.unpack_from("<I", body, 5)[0]
        for number, i in objects.items():
            self.where[i] = media.get(sounds.get(number))
        for path, tables in self.tables(self.packages(self.language)):
            for number, at, size in tables.get("file", ()):
                i = numbers.get(number)
                if i is not None:
                    self.where[i] = (path, at, size)


def fnv32(name):
    h = 2166136261
    for c in name.lower().encode():
        h = ((h * 16777619) & 0xFFFFFFFF) ^ c
    return h


class StarRailVoices(GameVoices):
    """Star Rail plays most lines through events of its sound engine (Wwise): the event starts an action, the
    action an object, and the object is a sound, or a container of sounds. The events and actions are in the
    packages common to all languages, the rest in those of the voice language.

    A battle at double speed has shorter lines of its own, which no list in the game names. In lines.json.gz
    they are called "#" and the number of their sound object. Those of a character newer than that list are
    looked for here (shorter.py)."""

    LANGUAGES = {"Japanese": "Japanese", "English": "English", "Chinese": "Chinese(PRC)", "Korean": "Korean"}
    PLAYER = "Trailblazer"
    LONG_FILE = 55000                 # nearly 3 s
    LOUD = re.compile("_skill_maze_", re.I)                       # techniques
    TEAM, PAGE = re.compile("_addtoteam_", re.I), re.compile("_addtoteam_|_growth_", re.I)
    IDLE = re.compile("_idleshow_", re.I)
    OUTSIDE = re.compile("_maze|_addtoteam_|_growth_", re.I)      # in the world, putting a team together, in menus
    GASPS = re.compile(r"_(hit|die|atk)\d*_|_hit\d*$", re.I)      # what somebody hits or is hit with: rarely words
    TEXTS = {"cn": "CHS", "chs": "CHS", "cht": "CHT", "en": "EN", "jp": "JP", "kr": "KR", "de": "DE", "fr": "FR", "es": "ES",
             "pt": "PT", "ru": "RU", "id": "ID", "th": "TH", "vi": "VI"}

    @classmethod
    def chosen_text(cls):
        value = registry_value((r"Software\Cognosphere\Star Rail", r"Software\miHoYo\崩坏：星穹铁道"),
                               "LanguageSettings_LocalTextLanguage")
        if isinstance(value, bytes):
            value = value.split(b"\0")[0].decode("ascii", "ignore")
        return cls.TEXTS.get(str(value).lower())

    def _windows(self):
        return [os.path.join(self.data, part, "Audio", "AudioPackage", "Windows")
                for part in ("StreamingAssets", "Persistent")]

    def folders(self, language):
        return [os.path.join(d, self.LANGUAGES[language]) for d in self._windows()]

    def common(self):
        return [p for d in self._windows() for p in sorted(glob.glob(os.path.join(glob.escape(d), "*.pck")))
                if os.path.basename(p).startswith(("Banks", "SFX", "Minimum"))]

    def chosen_language(self):
        try:
            with open(os.path.join(self._windows()[1], "AudioLangRedord.txt"), encoding="utf-8") as fh:   # (sic)
                name = json.load(fh).get("AudioLang", "")
        except (OSError, ValueError, AttributeError):
            return None
        return next((x for x in self.LANGUAGES if name.lower().startswith(x.lower())), None)

    def find(self):
        mine = self.packages(self.language)
        files, events, objects = {}, {}, {}
        for i, l in enumerate(self.lines):
            if l["file"].lower().startswith("ev_"):
                events.setdefault(fnv32(l["file"]), []).append(i)
            elif l["file"].startswith("#"):
                objects[int(l["file"][1:].split()[0])] = i
            else:
                files[file_id(f"{self.LANGUAGES[self.language]}/voice/{l['file']}.wem")] = i
        for path, tables in self.tables(p for p in mine if os.path.basename(p).startswith("External")):
            for number, at, size in tables.get("file", ()):
                i = files.get(number)
                if i is not None:
                    self.where[i] = (path, at, size)
        # the same names without "archive" are what is really played: also other recordings than those the game lists
        ours, played = {self.lines[i]["who"] for i in objects.values()}, {}
        for i, l in enumerate(self.lines) if ours else ():
            m = re.match(r"ev_archive_(vo.+?)(_0\d)?$", l["file"], re.I)
            if m and l["who"] not in ours and not self.GASPS.search(m[1]):
                for name in {m[1], m[1] + (m[2] or "")}:
                    played.setdefault(fnv32(f"ev_{name}"), []).append(i)
        # what the events start...
        starts, actions = {}, {}
        for _, kind, number, body in self._objects(self.common(), (3, 4)):
            if kind == 4 and (number in events or number in played):
                count, p = 0, 0
                while True:                              # a number in pieces of seven bits
                    count, p = count << 7 | body[p] & 127, p + 1
                    if not body[p - 1] & 128:
                        break
                starts[number] = struct.unpack_from(f"<{count}I", body, p)
            elif kind == 3 and len(body) >= 6 and body[1] == 4:          # "play"
                actions[number] = struct.unpack_from("<I", body, 2)[0]
        # ...and which sounds that is
        sounds, inside, media = {}, {}, {}
        for path, kind, number, body in self._objects([p for p in mine if os.path.basename(p).startswith("VoBanks")],
                                                      (2, 5, 6, 7, 9), media):
            if kind == 2:
                sounds[number] = struct.unpack_from("<I", body, 5)[0]
                body = body[14:]
            inside.setdefault(self._parent(body), []).append(number)

        def below(number, depth=0):
            if number in sounds:
                return [sounds[number]]
            return [s for k in inside.get(number, ()) for s in below(k, depth + 1)] if depth < 20 else []

        for number, i in objects.items():
            self.where[i] = media.get(sounds.get(number))
        own = {self.where[i] for i in objects.values()}      # (recordings that have a line of their own)

        def recordings(number):
            return [media[s] for a in starts.get(number, ()) if a in actions
                    for s in dict.fromkeys(below(actions[a])) if s in media and media[s] not in own]

        for number, who in events.items():
            found = recordings(number)
            for i in who:
                for k, place in enumerate(found):
                    if k:                                # recorded more than once
                        self.lines.append(copy.copy(self.lines[i]))
                        self.where.append(place)
                    else:
                        self.where[i] = place
        own.update(self.where)
        newer = {}                                           # who -> {a recording: the lines it may shorten}
        for number, which in played.items():
            for place in recordings(number):
                newer.setdefault(self.lines[which[0]]["who"], {}).setdefault(place, []).extend(which)
        for who, found in newer.items():
            self._shorter(who, found)

    def _shorter(self, who, found):
        """Gives the shorter recordings of a character newer than our list the text of the line they sound like."""
        from .shorter import assign

        lines = [i for i, l in enumerate(self.lines) if l["who"] == who and self.where[i] and l["file"][:3].lower() == "ev_"]
        try:
            of = assign({i: voice(self.read(i))[0] for i in lines},
                        [(voice(self._bytes(*place))[0], which) for place, which in found.items()])
        except (OSError, ValueError):
            return
        for place, i in zip(found, of):
            if i is not None:
                self.lines.append(copy.copy(self.lines[i]))
                self.where.append(place)


GAMES = {"genshinimpact.exe": ("genshin", GenshinVoices), "yuanshen.exe": ("genshin", GenshinVoices),
         "starrail.exe": ("starrail", StarRailVoices)}
