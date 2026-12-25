"""Build data/<game>/: every voice line of the playable characters, the name of its sound in the game's own
files, and the game's own text for it in every language wanted.

Usage: python tools/build_voices.py <AnimeGameData or TurnBasedGameData folder> [languages, e.g. EN,RU, or all]

data/<game>/lines.json.gz     [sound, whose, what it is (see below), title]
data/<game>/<LANG>.json.gz    the characters' names and the texts, in the same order
"""
import collections
import glob
import gzip
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LANGS = ("EN", "RU", "DE", "FR", "ES", "PT", "IT", "TR", "ID", "TH", "VI", "KR", "JP", "CHS", "CHT")
FIELD, LONG, FALLS, JAPANESE = 1, 2, 4, 8      # said out in the world or in battle; worth joining late; a character's
# last words; a word among shouts, heard in the Japanese recording: other voices may only shout there
PLAYER = {                        # what the player is called without a nickname
    "genshin": {"EN": "Traveler", "RU": "Путешественник", "DE": "Reisender", "FR": "Voyageur", "ES": "Viajero",
                "PT": "Viajante", "IT": "Viaggiatore", "TR": "Gezgin", "ID": "Pengembara", "TH": "นักเดินทาง",
                "VI": "Nhà Lữ Hành", "KR": "여행자", "JP": "旅人", "CHS": "旅行者", "CHT": "旅行者"},
    "starrail": {"EN": "Trailblazer", "RU": "Первопроходец", "DE": "Trailblazer", "FR": "Pionnier",
                 "ES": "Trazacaminos", "PT": "Desbravador", "ID": "Trailblazer", "TH": "ผู้บุกเบิก", "VI": "Nhà Khai Phá",
                 "KR": "개척자", "JP": "開拓者", "CHS": "开拓者", "CHT": "開拓者"}}


def load(*path):
    with open(os.path.join(*path), encoding="utf-8") as fh:
        return json.load(fh)


def text_map(root, lang):
    out = {}
    for name in sorted(glob.glob(os.path.join(root, "TextMap", f"TextMap*{lang}*.json"))):
        if re.fullmatch(rf"TextMap(_Medium)?{lang}(_\d+)?\.json", os.path.basename(name)):
            out.update(load(name))
    return out


def clean(text, gender="M", pronouns=None):
    """The text as the game shows it. gender: of the character who says it; the player is spoken of as a man."""
    other = "F" if gender == "M" else "M"
    t = text.lstrip("#").replace("\\n", "\n").replace("{NON_BREAK_SPACE}", "\u00a0")
    t = re.sub(r"\{\w+#SEXPRO\[(\w+)\|\w+\]\}", lambda m: (pronouns or {}).get(m[1], ""), t)
    t = re.sub(r"\{RUBY(_[BE])?#[^}]*\}", "", t)
    t = re.sub(r"\{%s#([^}]*)\}" % gender, r"\1", t)
    t = re.sub(r"\{%s#[^}]*\}" % other, "", t)
    t = re.sub(r"\{LAYOUT_[A-Z]+#([^}]*)\}", r"\1", t)
    t = re.sub(r"<[^>]+>", "", t)
    t = re.sub(r"(?<![«‹])\u00a0(?![:;!?»›%])", " ", t)       # only kept where a row must not be broken
    return re.sub(r"[ \t]+", " ", t).strip()


def version(root):
    """The game version the data is of, from the name of its latest commit."""
    try:
        name = subprocess.run(["git", "-C", root, "log", "-30", "--format=%s"], capture_output=True, text=True).stdout
    except OSError:
        name = ""
    m = re.search(r"\d+\.\d+\.\d+", name)
    return m[0] if m else ""


# ---------- Genshin Impact ----------
TRIGGERS = {"Dialog", "Fetter", "AnimatorEvent", "DungeonReminder", "Card", "JoinTeam", "WeatherMonologue", "Costume",
            "Gacha"}
# characters whose voice files go by another name than their icon
VOICE_NAME = {10000005: "hero", 10000007: "heroine", 10000048: "yanfei", 10000050: "thoma", 10000052: "raidenshogun",
              10000056: "kujousara", 10000058: "yaemiko", 10000059: "heizou", 10000061: "kirara", 10000078: "alhaitham",
              10000082: "baizhu", 10000083: "lynette", 10000084: "lyney", 10000093: "xianyun", 10000099: "emelie",
              10000114: "skirk", 10000133: "marionette"}
TRAVELER = {10000005: "M", 10000007: "F"}
SAID_LONG = ("Chat", "When ", "After ", "In the ", "Good ", "Opening Treasure Chest", "Joining Party", "Costume")
SAID = SAID_LONG + ("Boss", "Enemy", "Elemental", "Unsealing", "Fallen", "Low HP", "Ally at Low HP", "Heavy Hit Taken",
                    "Light Hit Taken", "Sprint", "Deploying", "Joining the Fight", "Charged Attack", "Climbing")
BOSSES = re.compile(r"^VO_monster[\\/]|_metatronboss_|LYAQ204_\d_(CS_)?tartaglia_|ZLLQ104_6_dahaka_", re.I)


def voice_items(root):
    """(what makes it play, its number, [(voice of whom, file)]); some entries have scrambled field names."""
    for path in glob.glob(os.path.join(root, "BinOutput", "Voice", "Items", "*.json")):
        for v in load(path).values():
            low = {k[0].lower() + k[1:]: x for k, x in v.items()}
            if low.get("gameTrigger") is not None:
                files = [(x.get("avatarName", ""), x.get("sourceFileName", "")) for x in low.get("sourceNames") or []]
                yield low["gameTrigger"], low.get("gameTriggerArgs"), files
                continue
            kind = next((x for x in v.values() if isinstance(x, str) and x in TRIGGERS), None)
            files = []
            for x in v.values():
                for y in x if isinstance(x, list) else ():
                    texts = [z for z in y.values() if isinstance(z, str)] if isinstance(y, dict) else []
                    wem = [z for z in texts if z.lower().endswith(".wem")]
                    if wem:
                        files.append((next((z for z in texts if z.lower().startswith("switch")), ""), wem[0]))
            numbers = [x for x in v.values() if isinstance(x, int) and not isinstance(x, bool) and x > 9]
            yield kind, max(numbers, default=None), files


def reminders(root):
    """{number: (the name of whoever says it, the text)} of what is written during a fight, as numbers of texts. (The
    name of the number's field is scrambled.)"""
    rows = load(root, "ExcelBinOutput", "ReminderExcelConfigData.json")
    key = next(k for k in rows[-1] if "Hash" not in k and all(type(r.get(k)) is int for r in rows)
               and len({r[k] for r in rows}) == len(rows))
    return {r[key]: (str(r.get("speakerTextMapHash")), str(r.get("contentTextMapHash"))) for r in rows}


def translated(lang):
    """{in English: in this language}, of Genshin's lines that are written nowhere in the game"""
    path = os.path.join(HERE, "genshin_words", f"{lang}.json")
    return load(path) if os.path.exists(path) else {}


def genshin(root):
    """[(sound, whose, title or "=" and the title itself, text)] with the numbers of the texts; the characters' names

    Besides what the profiles list: genshin_more.json, [a further recording, the line whose character says it, our
    texts, or none of ours if the words are the same; "only": "Japanese" if no other voice was listened to and it
    may just shout there]; and what bosses say. The game writes that itself, but not always.
    What enemies say in a fight is written nowhere: genshin_enemies.json, {"names": {in English: the number of the
    text}, "lines": [[the numbers of the sound objects that play it], whose voice it is, who that is (if we know),
    "Boss" or "Enemy", seconds, our texts or {"=": the number of the game's own}]}
    Our texts are the words of the recordings; for the other languages see genshin_words/<language>.json
    """
    avatars = {a["id"]: a for a in load(root, "ExcelBinOutput", "AvatarExcelConfigData.json")}
    files, bosses = collections.defaultdict(list), set()
    for kind, number, src in voice_items(root):
        if kind == "Fetter":
            files[number] += src
        elif kind == "DungeonReminder":
            bosses |= {(f, int(number)) for _, f in src if BOSSES.search(f)}
    rows, missing = [], collections.Counter()
    for f in load(root, "ExcelBinOutput", "FettersExcelConfigData.json"):
        who = f["avatarId"]
        switch = "switch_" + VOICE_NAME.get(who, avatars[who]["iconName"].split("_")[-1].lower())
        src = files.get(int(f["voiceFile"]), [])
        mine = [x for n, x in src if n.lower() == switch] or [x for n, x in src if not n]
        if not mine:
            missing[switch] += 1
        rows += [(x, who, str(f.get("voiceTitleTextMapHash")), str(f.get("voiceFileTextTextMapHash")))
                 for x in dict.fromkeys(mine)]
    names = {w: str(a["nameTextMapHash"]) for w, a in avatars.items()}
    listed, own, japanese = {r[0].lower(): r for r in rows}, {}, set()
    for sound, near, texts in load(HERE, "genshin_more.json"):
        if near.lower() in listed:
            _, who, title, text = listed[near.lower()]
            rows.append((sound, who, "=" + texts["title"] if "title" in texts else title, text))
            if "EN" in texts:
                own[sound] = texts
            if texts.get("only") == "Japanese":
                japanese.add(sound)
    said, english, long_ones = reminders(root), text_map(root, "EN"), set()
    for sound, number in sorted(bosses):
        name, text = said.get(number, ("", ""))
        if english.get(name) and english.get(text):
            who = "enemy " + english[name]
            names.setdefault(who, name)
            rows.append((sound, who, "=Boss", text))
            long_ones.add(sound)

    enemies = load(HERE, "genshin_enemies.json")
    for numbers, whose, name, title, seconds, texts in enemies["lines"]:
        who = f"enemy {whose}"
        names[who] = enemies["names"].get(name, "")
        for sound in (f"#{n}" for n in numbers):
            rows.append((sound, who, "=" + title, texts.get("=", rows[0][3])))
            if "EN" in texts:
                own[sound] = texts
            if seconds >= 2.5:
                long_ones.add(sound)

    def kind(sound, title):
        return (FIELD * title.startswith(SAID) | LONG * (title.startswith(SAID_LONG) or sound in long_ones)
                | FALLS * title.startswith("Fallen") | JAPANESE * (sound in japanese))

    return rows, names, set(TRAVELER), kind, missing, lambda who: TRAVELER.get(who, "M"), own


# ---------- Honkai: Star Rail ----------
SHORT_SAID = re.compile(r"_(atk|skill|ultra_skill|passive_skill|hit|die|support|assist)[_\d]")


def star_rail(root):
    """The battle, exploration and team lines are named by the event that plays them in the profile; those
    that are only in the profile, by their file."""
    excel = os.path.join(root, "ExcelOutput")
    avatars = {a["AvatarID"]: a for name in ("AvatarConfig.json", "AvatarConfigLD.json")
               if os.path.exists(os.path.join(excel, name)) for a in load(excel, name)}
    paths = {v["VoiceID"]: v.get("VoicePath") for v in load(excel, "VoiceConfig.json")}
    rows, missing = [], collections.Counter()
    for a in load(excel, "VoiceAtlas.json"):
        sound = a.get("AudioEvent") or paths.get(a.get("AudioID"))
        if not sound or a["AvatarID"] not in avatars:
            missing[a["AvatarID"]] += 1
            continue
        rows.append((sound, a["AvatarID"], str(a["VoiceTitle"]["Hash"]), str(a["Voice_M"]["Hash"])))

    def kind(sound, title):
        s = sound.lower()
        if not s.startswith("ev_"):
            return 0
        return FIELD | LONG * (not SHORT_SAID.search(s)) | FALLS * ("_die_" in s)

    names = {w: str(a["AvatarName"]["Hash"]) for w, a in avatars.items()}
    return rows, names, {w for w in avatars if w > 8000}, kind, missing, lambda who: "M", {}


ROW = re.compile(r"\s*([^:：「\n]{1,60}?)\s*(?::\s+|：\s*)(\S.*)")            # Clara: Hello.  克拉拉：你好。
QUOTED = re.compile(r"\s*([^:：「」\n]{1,30})「(.+)」\s*")                        # クラーラ「こんにちは」


def named(text):
    """(whose, what) of a row that begins with a name, or None."""
    m = QUOTED.fullmatch(text) or ROW.fullmatch(text)
    return (m[1], m[2]) if m else None


def said_by(texts):
    """Names in front of the rows of a line that two characters say together ("Clara: ...", "Svarog: ...")."""
    out = set()
    for t in texts:
        rows = [named(r) for r in t.split("\n") if r.strip()]
        if len(rows) > 1 and all(rows):
            out.update(r[0] for r in rows)
    return out


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with open(path, "wb") as fh, gzip.GzipFile(filename="", mode="wb", fileobj=fh, mtime=0) as z:   # same data, same file
        z.write(raw)
    return os.path.getsize(path) // 1024


def main(root, langs="EN"):
    game = "starrail" if os.path.exists(os.path.join(root, "ExcelOutput", "VoiceAtlas.json")) else "genshin"
    langs = LANGS if langs == "all" else tuple(langs.split(","))
    rows, names, players, kind, missing, gender, own = (star_rail if game == "starrail" else genshin)(root)
    out = os.path.join(HERE, "..", "data", game)
    english = text_map(root, "EN")
    manual = {}                                       # Genshin's names for pronouns -> their texts
    if os.path.exists(os.path.join(root, "ExcelBinOutput", "ManualTextMapConfigData.json")):
        manual = {m["textMapId"]: str(m["textMapContentTextMapHash"])
                  for m in load(root, "ExcelBinOutput", "ManualTextMapConfigData.json") if "PRONOUN" in m["textMapId"]}
    lines, keep, whose, seen = [], [], [], set()
    for row in rows:
        sound, who, title, text = row
        if sound.lower() in seen or not english.get(text, "").strip():
            missing["no text"] += sound.lower() not in seen
            continue
        seen.add(sound.lower())
        if who not in whose:
            whose.append(who)
        t = title[1:] if title.startswith("=") else clean(english.get(title, ""))
        lines.append([sound, whose.index(who), kind(sound, t), t])
        keep.append(row)
    size = write(os.path.join(out, "lines.json.gz"),
                 {"game": game, "version": version(root), "players": [whose.index(w) for w in whose if w in players],
                  "lines": lines})
    print(f"{game} {version(root)}: {len(lines)} lines of {len(whose)} characters, {size} KB")
    for lang in langs:
        words = english if lang == "EN" else text_map(root, lang)
        if not words:
            print(f"  {lang}: no texts")
            continue
        pronouns = {k: words.get(h, "") for k, h in manual.items()}
        ours = translated(lang) if own else {}
        texts = [own[r[0]].get(lang) or ours.get(own[r[0]]["EN"]) or own[r[0]]["EN"] if r[0] in own else
                 clean(words.get(r[3]) or english[r[3]], gender(r[1]), pronouns) for r in keep]
        both = said_by(texts)
        speaker = {}                                  # a line said by somebody else, or by two at once
        for i, t in enumerate(texts):
            m = named(t.split("\n", 1)[0])
            if m and m[0] in both:
                one = "\n" not in t
                speaker[i], texts[i] = (m if one else ("", t))
        speaker.update((i, "") for i, r in enumerate(keep) if not names[r[1]])        # an enemy whose name we don't know
        people = ["" if w in players else clean(words.get(names[w]) or english.get(names[w], "???")) for w in whose]
        size = write(os.path.join(out, f"{lang}.json.gz"), {"player": PLAYER[game].get(lang, ""), "speakers": people, "text": texts, "speaker": speaker})
        print(f"  {lang}: {size} KB" + (f", said by others or together: {len(speaker)} ({', '.join(sorted(both))})" if both else ""))
    if missing:
        print(f"  without a sound, a character or a text: {sum(missing.values())} {missing.most_common(6)}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
