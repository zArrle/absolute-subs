"""Newer texts are fetched, checked, and used; anything odd leaves the old ones in place."""
import gzip
import hashlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
from unittest import mock

import fake_game  # noqa: F401  (finds the program)

from absolutesubs import config, texts


def packed(x):
    return gzip.compress(json.dumps(x).encode())


class Texts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.own, self.user = os.path.join(tmp.name, "program"), os.path.join(tmp.name, "user")
        for name, value in (("PROGRAM", self.own), ("USER", self.user)):
            p = mock.patch.object(config, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.files = {f"genshin/{f}.json.gz": packed([f]) for f in ("lines", "EN", "RU")}
        os.makedirs(os.path.join(self.own, "data", "genshin"))
        with open(os.path.join(self.own, "data", "index.json"), "w") as fh:
            json.dump(self.index("7.3.0", "2026-12-25T00:00:00Z"), fh)

    def index(self, version, made, **more):
        return {"genshin": dict({"format": 1, "version": version, "made": made, "files": {
            os.path.basename(k)[:-8]: hashlib.sha256(v).hexdigest() for k, v in self.files.items()}}, **more)}

    def fetch(self, index):
        asked = []

        def get(name, seconds):
            asked.append(name)
            return json.dumps(index).encode() if name == "index.json" else self.files[name]
        return get, asked

    def test_newer_ones_are_used(self):
        get, asked = self.fetch(self.index("7.4.0", "2027-01-20T00:00:00Z"))
        self.assertEqual(texts.update("genshin", "RU", get), "7.4.0")
        self.assertEqual(asked, ["index.json", "genshin/lines.json.gz", "genshin/EN.json.gz", "genshin/RU.json.gz"])
        new = texts.folder("genshin", "RU")
        self.assertEqual(new, os.path.join(self.user, "texts", "genshin"))
        with gzip.open(os.path.join(new, "RU.json.gz"), "rt") as fh:
            self.assertEqual(json.load(fh), ["RU"])
        self.assertIsNone(texts.update("genshin", "RU", get))                    # they are here now
        # a language that wasn't fetched: the program's own, until it has been
        self.assertEqual(texts.folder("genshin", "KR"), os.path.join(self.own, "data", "genshin"))

    def test_packed_or_not(self):
        """In the repository and when fetched they are packed; the program that is given out has them unpacked."""
        folder = os.path.join(self.own, "data", "genshin")
        self.assertFalse(texts.has(folder, "EN"))
        with open(os.path.join(folder, "EN.json.gz"), "wb") as fh:
            fh.write(gzip.compress(json.dumps(["Köln", "packed"]).encode()))
        self.assertTrue(texts.has(folder, "EN"))
        self.assertEqual(texts.read(folder, "EN"), ["Köln", "packed"])
        with open(os.path.join(folder, "EN.json"), "w", encoding="utf-8") as fh:
            json.dump(["Köln", "plain"], fh, ensure_ascii=False)
        self.assertEqual(texts.read(folder, "EN"), ["Köln", "plain"])

    def test_the_program_may_bring_newer_ones(self):
        get, _ = self.fetch(self.index("7.2.0", "2026-11-01T00:00:00Z"))
        self.assertIsNone(texts.update("genshin", "EN", get))
        self.assertEqual(texts.folder("genshin", "EN"), os.path.join(self.own, "data", "genshin"))

    def test_damaged_ones_are_not_kept(self):
        get, _ = self.fetch(self.index("7.4.0", "2027-01-20T00:00:00Z"))
        self.files["genshin/RU.json.gz"] = b"something else"
        with self.assertRaises(ValueError):
            texts.update("genshin", "RU", get)
        self.assertEqual(texts.folder("genshin", "RU"), os.path.join(self.own, "data", "genshin"))
        self.assertEqual(os.listdir(os.path.join(self.user, "texts")), ["program"])

    def test_files_of_a_later_kind_are_left_alone(self):
        get, asked = self.fetch(self.index("8.0.0", "2027-08-20T00:00:00Z", format=2))
        self.assertIsNone(texts.update("genshin", "EN", get))
        self.assertEqual(asked, ["index.json"])

    def test_no_connection(self):
        def nothing(name, seconds):
            raise OSError("no connection")
        with mock.patch.object(texts, "_fetch", nothing), mock.patch("builtins.print"):
            texts.refresh("genshin", "EN")
        self.assertEqual(texts.folder("genshin", "EN"), os.path.join(self.own, "data", "genshin"))

    def test_a_newer_program_is_noticed(self):
        self.assertIsNone(texts.newer_program())
        index = self.index("7.3.0", "2026-12-25T00:00:00Z")
        for version, noticed in (("0.0.1", None), (texts.__version__, None), ("99.1.0", "99.1.0"), ("rubbish", None)):
            get, _ = self.fetch(dict(index, program=version))
            texts.update("genshin", "EN", get)
            self.assertEqual(texts.newer_program(), noticed, version)

    def test_another_address_where_the_first_is_out_of_reach(self):
        asked, away = [], ["raw.githubusercontent.com"]

        def answer(request, timeout):
            asked.append(request.full_url)
            if any(x in request.full_url for x in away):
                raise urllib.error.URLError("no way")
            return io.BytesIO(b"here")
        homes = list(texts.HOMES)
        with mock.patch.object(texts, "HOMES", homes), mock.patch("urllib.request.urlopen", answer):
            self.assertEqual(texts._fetch("index.json", 5), b"here")
            self.assertEqual(len(asked), 2)
            self.assertEqual(texts._fetch("genshin/EN.json.gz", 5), b"here")        # the one that answered, at once
            self.assertEqual(len(asked), 3)
            self.assertTrue(asked[-1].endswith("/data/genshin/EN.json.gz") and "jsdelivr" in asked[-1])
            away.append("jsdelivr")
            with self.assertRaises(OSError):                                        # neither: the caller goes on without
                texts._fetch("index.json", 5)


if __name__ == "__main__":
    unittest.main()
