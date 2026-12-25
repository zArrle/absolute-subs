"""Star Rail's lines that the game lists nowhere, put into the texts built by build_voices.py: the shorter ones for
battles at double speed, what is said while somebody stands idle, in some events, and by enemies.

There is no text of the game's own for them. What they say was written down from the recordings and translated by us:
starrail_short.json, and starrail_words/<language>.json for the languages not in there ({in English: in this language}).
In a language without a translation those that shorten a line of the game get its text.

Usage: python tools/add_short.py <the folder data/starrail>

starrail_short.json: [the number of the sound object, the event that plays it, the game's line it belongs to (or
whose character says it), whether that line says the same, {language: text, or [who says it, text]}, seconds until
the words begin (if they don't at once)]

No line of the game (""): an enemy says it, [who says it, text] in every language given.
"*": n among the texts: this recording has only the n-th row (from 0) of the game's own line, which two characters
say in turn. That is its text in the languages not given.
"""
import gzip
import json
import os
import re
import sys

from build_voices import FIELD, write

HERE = os.path.dirname(os.path.abspath(__file__))


def read(path):
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def title(event, line):
    """What the line is listed as."""
    if event == line[0]:
        return line[3]
    return "Standing Idle" if "idleshow" in event else "In an Event" if "ev_maze_" in event else "At double speed: " + line[3]


def part(text, n, names):
    """[who says it, text] of one row of a line that two say in turn: "Name: text" or 「text」 after the name."""
    row = text.split("\n")[n]
    who = next((x for x in sorted(filter(None, names), key=len, reverse=True) if row.startswith(x)), None) \
        or re.match(r"[^:：「«]+", row)[0].strip()
    said = re.sub(r"^[\s:：]+", "", row[len(who):]).strip()
    if said[:1] in "«「" and said[-1:] in "»」":
        said = said[1:-1]
    return [who, said]


def words_of(lang):
    """{in English: in this language}, of texts and names"""
    try:
        with open(os.path.join(HERE, "starrail_words", f"{lang}.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}


def given(texts, lang, words):
    """Our text in this language, or [who says it, text], or None"""
    en = texts.get("EN")
    if lang in texts or en is None:
        return texts.get(lang)
    if isinstance(en, list):
        return [words.get(en[0], en[0]), words[en[1]]] if en[1] in words else None
    return words.get(en)


def main(folder):
    with open(os.path.join(HERE, "starrail_short.json"), encoding="utf-8") as fh:
        short = json.load(fh)
    path = os.path.join(folder, "lines.json.gz")
    db = read(path)
    lines = [l for l in db["lines"] if not l[0].startswith("#")]
    at = {l[0].lower(): i for i, l in enumerate(lines)}
    own, people = len(lines), 1 + max(l[1] for l in lines)
    enemies = {}                                          # their names in English -> in every language given
    for _, _, near, _, texts, *_ in short:
        if not near:
            enemies.setdefault(texts["EN"][0], {}).update({lang: name for lang, (name, _) in texts.items()})
    known = {en: i for i, en in enumerate(read(os.path.join(folder, "EN.json.gz"))["speakers"][:people])}
    rows = []                                             # (the game's line it belongs to, ours, says the same, texts)
    for number, event, near, same, texts, *later in short:
        i = at.get(near.lower())
        if near and i is None:
            continue
        who, listed = (lines[i][1], title(event, lines[i])) if near else (people + list(enemies).index(texts["EN"][0]), "Enemy")
        rows.append((i, [f"#{number} {event}", who, FIELD, listed, *(s for s in later if s)], same, texts))
    db["lines"] = lines + [ours for _, ours, _, _ in rows]
    write(path, db)
    for name in sorted(os.listdir(folder)):
        lang = name[:-8]
        if lang == "lines":
            continue
        words, more = read(os.path.join(folder, name)), words_of(lang)
        words["text"], words["speaker"] = words["text"][:own], {k: v for k, v in words["speaker"].items() if int(k) < own}
        called = words["speakers"][:people]               # (some enemies are characters of the game's list, too)
        words["speakers"] = called + [names.get(lang) or (called[known[en]] if en in known else more.get(en, en))
                                      for en, names in enemies.items()]
        for i, _, same, texts in rows:
            if i is None:
                words["text"].append((given(texts, lang, more) or texts["EN"])[1])
                continue
            text = given(texts, lang, more) or (part(words["text"][i], texts["*"], words["speakers"]) if "*" in texts else
                                       words["text"][i] if same else texts["EN"])
            n = str(len(words["text"]))
            if isinstance(text, list):                    # by somebody else, or ("") by two in turn
                words["speaker"][n], text = text
            elif text == words["text"][i] and str(i) in words["speaker"]:
                words["speaker"][n] = words["speaker"][str(i)]
            words["text"].append(text)
        write(os.path.join(folder, name), words)
    print(f"{len(rows)} short lines added to {own}, {sum(i is None for i, *_ in rows)} of them by {len(enemies)} enemies"
          + (f"; {len(short) - len(rows)} belong to nobody" if len(rows) < len(short) else ""))


if __name__ == "__main__":
    main(sys.argv[1])
