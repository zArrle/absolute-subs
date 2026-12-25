"""The texts in data/ are whole. Run before new ones are published, too (.github/workflows/texts.yml)."""
import gzip
import hashlib
import json
import os
import re
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from absolutesubs.words import LANGUAGES  # noqa: E402  (nothing here needs more than Python itself)

DATA = os.path.join(ROOT, "data")
FIELD = 1                                                      # said out in the world or in battle
LEAST = {"genshin": (9500, 15), "starrail": (5600, 13)}        # lines and languages: there will only be more


def load(*path):
    with gzip.open(os.path.join(DATA, *path) + ".json.gz", "rt", encoding="utf-8") as fh:
        return json.load(fh)


@unittest.skipUnless(os.path.exists(os.path.join(DATA, "index.json")), "no texts here")
class Data(unittest.TestCase):
    def test_the_index_is_right(self):
        with open(os.path.join(DATA, "index.json"), encoding="utf-8") as fh:
            index = json.load(fh)
        self.assertRegex(index.pop("program"), r"^(\d+\.\d+\.\d+)?$")
        self.assertIn("genshin", index)
        for game, about in index.items():
            here = {f[:-8] for f in os.listdir(os.path.join(DATA, game))}
            self.assertEqual(here, set(about["files"]))
            self.assertRegex(about["made"], r"^20\d\d-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
            for f, checksum in about["files"].items():
                with open(os.path.join(DATA, game, f"{f}.json.gz"), "rb") as fh:
                    data = fh.read()
                self.assertEqual(hashlib.sha256(data).hexdigest(), checksum, f"{game}/{f}")
                self.assertLess(len(data), 4 << 20)

    def test_every_line_has_its_text(self):
        for game, (least, languages) in LEAST.items():
            d = load(game, "lines")
            rows = d["lines"]
            self.assertGreater(len(rows), least)
            self.assertGreater(sum(bool(r[2] & FIELD) for r in rows), least * 0.45)
            self.assertEqual(len({r[0] for r in rows}), len(rows), "a sound is there twice")
            self.assertTrue(all(re.match(r"#\d+( |$)", r[0]) for r in rows if r[0].startswith("#")))
            here = [f[:-8] for f in os.listdir(os.path.join(DATA, game)) if not f.startswith("lines")]
            self.assertGreaterEqual(len(here), languages)
            for language in here:
                with self.subTest(game=game, language=language):
                    self.assertIn(language, LANGUAGES)
                    t = load(game, language)
                    self.assertEqual(len(t["text"]), len(rows))
                    self.assertTrue(all(isinstance(x, str) and x.strip() for x in t["text"]))
                    self.assertGreater(max(r[1] for r in rows) + 1, 60)
                    self.assertEqual(len(t["speakers"]), max(r[1] for r in rows) + 1)
                    left = [x for x in t["text"] if re.search(r"[{}<>]|\\n", x.replace("{NICKNAME}", ""))]
                    self.assertLess(len(left), 3, left[:3])               # nothing of the game's own marks
                    # nobody reads these texts before players see them: they come from others, so nothing odd gets through
                    self.assertLess(max(len(x) for x in t["text"] + t["speakers"]), 5000)
                    self.assertFalse([x for x in t["text"] + t["speakers"] if re.search(r"https?:|\bwww\.[a-z]|://", x, re.I)])


if __name__ == "__main__":
    unittest.main()
