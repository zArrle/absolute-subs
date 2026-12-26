import gzip
import json
import os
import re
import shutil
import tempfile
import unittest
from unittest import mock

import fake_game
import numpy as np

from absolutesubs import native
from absolutesubs.native import voice
from absolutesubs.voices import GAMES, JAPANESE


class Native(unittest.TestCase):
    def test_every_processor_finds_the_same(self):
        """The comparing is there twice, for processors with AVX2 and for the others."""
        rng = np.random.default_rng(3)
        lines = [rng.standard_normal(9000).astype(np.float32) * np.abs(np.sin(np.arange(9000) / 700 + i)).astype(np.float32)
                 for i in range(20)]
        found, flats = [], []
        try:
            for kind in (0, -1):
                native.LIB.hv_fast(kind)
                evened = [native.flat(h, True) for h in lines]
                flats.append(evened[5])
                for n, lx, half in ((4096, 1600, True), (4096, 1600, False), (8192, 4000, True)):
                    bank = native.Bank(n, lx, len(lines), half=half)
                    for i, h in enumerate(evened):
                        bank.put(i, h[:n])
                    x = native.flat(lines[7] * 0.5 + rng.standard_normal(9000).astype(np.float32) * 0)[300:300 + lx]
                    hits = bank.search(x, 0.5)
                    self.assertEqual([(i, lag) for i, lag, _ in hits], [(7, 300)])
                    found.append(hits[0][2])
        finally:
            native.LIB.hv_fast(-1)
        np.testing.assert_allclose(found[:3], found[3:], atol=1e-3)
        np.testing.assert_allclose(flats[0], flats[1], atol=1e-3)

    def test_it_is_what_the_formula_says(self):
        """The search against the plain correlation, for every line: where it agrees best, and how well."""
        rng = np.random.default_rng(5)
        try:
            for kind in (0, -1):
                native.LIB.hv_fast(kind)
                for n, lx in ((2048, 1000), (4096, 1600), (8192, 4000)):
                    lines = [rng.standard_normal(n) * (np.arange(n) % 1500 < 900) for _ in range(9)]
                    banks = [native.Bank(n, lx, k, half=True) for k in (4, 5, 3)]
                    for k, h in enumerate(lines):
                        if k != 2:                           # (its place stays empty)
                            banks[k > 3].put(k - 4 * (k > 3), h)
                    x = rng.standard_normal(lx) + lines[6][320:320 + lx]
                    found = native.Bank.search_all(banks, x, 0.0)
                    self.assertEqual([h[0] for h in found[0]] + [4 + h[0] for h in found[1]], [0, 1, 3, 4, 5, 6, 7, 8])
                    self.assertEqual(found[2], [])
                    for i, lag, r in found[0] + [(4 + i, lag, r) for i, lag, r in found[1]]:
                        spectrum = lambda v: np.fft.rfft(v, n)[:n // 4]                     # up to 2 kHz
                        low = np.fft.irfft(spectrum(lines[i]), n // 2) / 2
                        c = np.fft.irfft(np.conj(spectrum(x)) * spectrum(lines[i]), n // 2)[:(n - lx) // 32 * 16] / 2
                        e = np.cumsum(np.concatenate([[0], low ** 2]))
                        at = np.arange(len(c)) // 8 * 8                                     # (the energy at every 8th place)
                        size = np.sqrt((e[np.minimum(at + lx // 2, len(e) - 1)] - e[at]) * (np.abs(spectrum(x)[1:]) ** 2).sum() * 4 / n)
                        self.assertAlmostEqual(r, float((c / size).max()), delta=0.004)     # (the lines are kept with 8 bits)
                        self.assertAlmostEqual(r, float((c / size)[lag // 2]), delta=0.004)
                        self.assertEqual(i == 6, r > 0.3)
                    self.assertEqual({lag for i, lag, _ in found[1] if i == 2}, {320})
        finally:
            native.LIB.hv_fast(-1)


class Voices(unittest.TestCase):
    def game(self, make):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        exe, data, sounds = make(tmp.name)
        kind = GAMES[os.path.basename(exe).lower()][1]
        v = kind(exe, data, "EN", "Japanese")
        self.addCleanup(v.close)
        return v, sounds

    def check(self, make):
        v, sounds = self.game(make)
        self.assertEqual(len(v), len(sounds))
        self.assertEqual(v.language, "Japanese")
        for i, x in enumerate(sounds):
            a, n = voice(v.read(i))
            self.assertAlmostEqual(n, len(x) // 6, delta=45 if v.lines[i]["title"] == "Boss" else 0)    # (whole blocks)
            want = x[::6]
            self.assertGreater(np.corrcoef(a[:len(want)], want[:len(a)])[0, 1], 0.85)
        v.set_text("RU")
        self.assertIn("фраза", v.lines[3]["text"])
        self.assertEqual(v.player, "Путешественник")
        v.set_text("XX")                          # no such language: English
        self.assertIn("line number 3", v.lines[3]["text"])

    def test_places_are_looked_for_once(self):
        for make in (fake_game.genshin, fake_game.star_rail):
            with self.subTest(make.__name__), tempfile.TemporaryDirectory() as d:
                exe, data, _ = make(d)
                kind, notes = GAMES[os.path.basename(exe).lower()][1], os.path.join(d, "learned", "places.json")
                a = kind(exe, data, "EN", "Japanese", notes)
                with mock.patch.object(kind, "find", side_effect=AssertionError("looked again")):
                    b = kind(exe, data, "RU", "Japanese", notes)
                    self.assertEqual(a.where, b.where)
                    self.assertEqual([l["file"] for l in a.lines], [l["file"] for l in b.lines])
                    self.assertIn("фраза", b.lines[-1]["text"])
                    self.assertEqual(voice(b.read(0))[1], voice(a.read(0))[1])
                a.close()
                b.close()
                os.utime(a.where[0][0], (1, 1))                       # the game has been updated
                with mock.patch.object(kind, "find", autospec=True, side_effect=kind.find) as again:
                    c = kind(exe, data, "EN", "Japanese", notes)
                    self.assertEqual((c.where, again.call_count), (a.where, 1))
                with open(notes, "w") as fh:                          # damaged notes do no harm
                    fh.write('{"of": 1')
                self.assertEqual(kind(exe, data, "EN", "Japanese", notes).where, a.where)

    def test_words_heard_only_in_japanese(self):
        """What was listened to in the Japanese recordings only isn't written for other voices, which may just shout."""
        with tempfile.TemporaryDirectory() as d:
            exe, data, _ = fake_game.genshin(d)
            assets = os.path.join(d, "GenshinImpact_Data", "StreamingAssets", "AudioAssets")
            shutil.copytree(os.path.join(assets, "Japanese"), os.path.join(assets, "English(US)"))
            path = os.path.join(data, "lines.json.gz")
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                db = json.load(fh)
            n = next(i for i, l in enumerate(db["lines"]) if l[0] == "#777")
            for mark, there in ((0, True), (JAPANESE, False)):
                db["lines"][n][2] |= mark
                with gzip.open(path, "wt", encoding="utf-8") as fh:
                    json.dump(db, fh)
                for language in ("Japanese", "English(US)"):
                    v = GAMES["genshinimpact.exe"][1](exe, data, "EN", language)
                    self.assertEqual((v.language, v.where[n] is not None), (language, there or language == "Japanese"))
                    v.close()

    def test_genshin(self):
        self.check(fake_game.genshin)

    def test_star_rail(self):
        self.check(fake_game.star_rail)

    def test_short_lines_of_a_newcomer(self):
        """A character our list doesn't know yet: the shorter recordings for battles at double speed are found all the
        same, and get the text of the line they shorten. Gasps, copies, and what our list does know are left alone."""
        v, sounds = self.game(fake_game.star_rail)
        names = [l["file"] for l in v.lines]
        known = next(l["who"] for l in v.lines if l["file"].startswith("#"))
        three = next(i for i, f in enumerate(names) if v.lines[i]["who"] != known and f.endswith("_02"))
        event = re.sub("_0.$", "", names[three]).replace("archive_", "")
        x, rate = sounds[three], fake_game.RATE
        old = next(i for i, f in enumerate(names) if v.lines[i]["who"] == known and f.endswith("_01"))
        more = [(event, np.concatenate([np.zeros(rate // 9), x[len(x) // 3:]])),          # only the end of it
                (event + "_01", fake_game.speech(three - 1, 0.4)),                         # a gasp
                (names[three].replace("archive_", ""), x),                                 # a copy
                (names[old].replace("archive_", ""), sounds[old][len(sounds[old]) // 3:])]
        w, _ = self.game(lambda d: fake_game.star_rail(d, more))
        self.assertEqual([(l["n"], l["text"]) for l in w.lines[w.listed:]], [(three, v.lines[three]["text"])])


if __name__ == "__main__":
    unittest.main()
