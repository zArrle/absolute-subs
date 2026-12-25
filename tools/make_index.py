"""Writes data/index.json: what the texts are of, when they were made, and a checksum of every file.
A game whose files haven't changed keeps its date.

    make_index.py             after new texts were built
    make_index.py 1.2.0       ...or this version of the program is out: those who have an older one are told"""
import datetime
import glob
import gzip
import hashlib
import json
import os
import re
import sys

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")


def main(program=None, sources=None):
    """sources: {game: the commit its texts were made from}"""
    path = os.path.join(DATA, "index.json")
    try:
        with open(path, encoding="utf-8") as fh:
            old = json.load(fh)
    except FileNotFoundError:
        old = {}
    program = program or old.get("program", "")
    if program and not re.fullmatch(r"\d+\.\d+\.\d+", program):
        sys.exit(f"{program}? A version looks like 1.2.0")
    index = {"program": program}
    for lines in sorted(glob.glob(os.path.join(DATA, "*", "lines.json.gz"))):
        game = os.path.basename(os.path.dirname(lines))
        files = {}
        for f in sorted(glob.glob(os.path.join(DATA, game, "*.json.gz"))):
            with open(f, "rb") as fh:
                files[os.path.basename(f)[:-len(".json.gz")]] = hashlib.sha256(fh.read()).hexdigest()
        with gzip.open(lines, "rt", encoding="utf-8") as fh:
            version = json.load(fh)["version"]
        same = old.get(game, {}).get("files") == files
        made = old[game]["made"] if same else datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        source = (sources or {}).get(game) or old.get(game, {}).get("source", "")
        index[game] = {"format": 1, "version": version, "made": made, "source": source, "files": files}
        print(f"{game} {version}: {'nothing new' if same else 'new'}, {len(files) - 1} languages")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(index, fh, indent=1)
        fh.write("\n")


if __name__ == "__main__":
    main(*sys.argv[1:2])
