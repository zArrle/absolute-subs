"""What has been learned of the lines is kept in a file: the next start only reads it."""
import os
import tempfile
import unittest
from unittest import mock

import fake_game
import numpy as np

from absolutesubs import finder, learned
from absolutesubs.native import SR, Bank, voice
from absolutesubs.voices import GAMES


class Keeping(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "learned", "lines.bin")

    def some(self):
        rng, bank = np.random.default_rng(3), Bank(2048, 1000, 9, half=True)
        lines = [rng.standard_normal(2048).astype(np.float32) for _ in range(9)]
        for k in (0, 1, 2, 4, 5, 6, 7):                  # (one is missing in the middle, and the last one)
            bank.put(k, lines[k])
        return bank, lines, {"a bank": bank, "numbers": np.array([[1, 2], [3, 40000]]), "none": np.zeros((0, 2), int)}

    def test_it_comes_back_as_it_was(self):
        bank, lines, parts = self.some()
        learned.save(self.path, ["then", 1], parts)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["lines.bin"])
        for copy in (False, True):
            back = learned.load(self.path, ["then", 1], copy)
            self.assertEqual(back["numbers"].tolist(), [[1, 2], [3, 40000]])
            self.assertEqual(back["none"].tolist(), [])
            for k in range(9):
                x = lines[k][300:1300] + 0.5
                self.assertEqual(back["a bank"].search(x, 0.2), bank.search(x, 0.2))
            self.assertEqual([h[:2] for h in back["a bank"].search(lines[5][300:1300], 0.5)], [(5, 300)])
        learned.save(self.path, ["then", 2], parts)      # (the copy isn't in its way, and neither is what was read before)
        self.assertIsNone(learned.load(self.path, ["then", 1]))

    def test_anything_else_is_learned_anew(self):
        _, _, parts = self.some()
        self.assertIsNone(learned.load(self.path, ["then"]))
        learned.save(self.path, ["then"], parts)
        with open(self.path, "rb") as fh:
            whole = fh.read()

        def write(data):
            with open(self.path, "wb") as fh:
                fh.write(data)

        for what, data in (("another time", None), ("cut off", whole[:-64]), ("longer", whole + b"\0" * 64), ("nothing", b""),
                           ("a hole", whole[:3000] + bytes(64) + whole[3064:]), ("its list", whole[:30] + b"?" + whole[31:])):
            with self.subTest(what):
                if data is not None:
                    write(data)
                self.assertIsNone(learned.load(self.path, ["now"] if data is None else ["then"]))
        write(whole)
        self.assertIsNotNone(learned.load(self.path, ["then"]))

    def test_a_full_disk_does_no_harm(self):
        _, _, parts = self.some()
        os.makedirs(self.path + ".new")                  # (it can't be written there)
        learned.save(self.path, [], parts)
        self.assertFalse(os.path.exists(self.path))


class TheSecondTime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.exe, cls.data, _ = fake_game.star_rail(cls.tmp.name)
        cls.keep, cls.party = os.path.join(cls.tmp.name, "lines.bin"), os.path.join(cls.tmp.name, "party.json")

    def start(self):
        voices = GAMES[os.path.basename(self.exe).lower()][1](self.exe, self.data, "EN", "Japanese")
        self.addCleanup(voices.close)
        self.read, real = [], voices.read
        voices.read = lambda i: self.read.append(i) or real(i)
        return voices, finder.Finder(voices, lambda m: None, {"nickname": ""}, party_file=self.party, background=False,
                                     keep=self.keep)

    def found(self, voices, f):
        """What all the looks find in every line"""
        out = []
        for i in [i for i, l in enumerate(voices.lines) if l["field"] and voices.where[i]][:12]:
            f.hear(voice(voices.read(i))[0][:SR] * 0.3)
            out.append([f.look_at_everybody(long_too) for long_too in (False, True)] + [f.look_at_loud() if f.loud else None])
        return out

    def test_known_from_last_time(self):
        for p in (self.keep, self.party, self.party[:-4] + "bin"):
            if os.path.exists(p):
                os.remove(p)
        voices, f = self.start()
        self.assertFalse(f.learn_everybody())
        known, own = f.learned, f.everybody
        f.learn_everybody(only_read=True)
        self.assertIs(f.everybody, own)                  # (there is no file yet)
        f.set_party([0, 1])
        first = self.found(voices, f)
        f._keep_everybody()                              # from now on the lines are in the file
        self.assertIsNot(f.everybody, own)
        self.assertIsNotNone(f.everybody[0][1][0]._made)
        self.assertEqual([[which for _, which in two] for _, *two in f.everybody], [[which for _, which in two] for _, *two in own])
        self.assertEqual(f.learned, known)
        lead = f._lead.tolist()
        f.close()
        voices, f = self.start()
        self.assertEqual(f.party, [0, 1])
        self.assertTrue(f.learn_everybody())
        self.assertEqual(self.read, [])                  # not one voice file is touched
        self.assertEqual((f.learned, f._lead.tolist()), (known, lead))
        self.assertEqual(self.found(voices, f), first)
        self.assertEqual([len(which) for _, which in f._kits[0]], [len(which) for _, which in f._kit(0)])
        written = os.stat(self.party[:-4] + "bin").st_mtime_ns
        f.set_party([1, 0])
        f.close()                                        # the same party: nothing to write
        self.assertEqual(os.stat(self.party[:-4] + "bin").st_mtime_ns, written)
        voices, f = self.start()
        voices.lines[3]["skip"] += 0.5                   # our list of the lines has changed
        f._as_of = None
        self.assertFalse(f.learn_everybody())
        with mock.patch.object(finder, "__version__", "another"):
            self.assertFalse(self.start()[1].learn_everybody())

    def test_what_could_not_be_read_is_tried_again(self):
        self.addCleanup(setattr, self, "keep", self.keep)
        self.keep = os.path.join(self.tmp.name, "other.bin")
        for trouble in PermissionError("the game is writing it"), MemoryError():
            with self.subTest(trouble), mock.patch("traceback.print_exc"):
                voices, f = self.start()
                real, missing = voices.read, next(i for i, l in enumerate(voices.lines) if l["field"] and voices.where[i])

                def read(i):
                    if i == missing:
                        raise trouble
                    return real(i)

                voices.read = read
                f.learn_everybody()
                self.assertNotIn(missing, f.learned)
                self.assertGreater(len(f.learned), 20)   # (all the others are known)
                f.keep_everybody()
                self.assertFalse(os.path.exists(self.keep))

    def test_the_game_files_are_out_of_reach(self):
        voices = self.start()[0]
        with mock.patch.object(type(voices), "now", side_effect=PermissionError("the game is being updated")):
            f = self.start()[1]
            self.assertFalse(f.learn_everybody())
            before = os.path.getmtime(self.keep) if os.path.exists(self.keep) else None
            f.keep_everybody()
            f.close()
            self.assertEqual(os.path.getmtime(self.keep) if os.path.exists(self.keep) else None, before)


if __name__ == "__main__":
    unittest.main()
