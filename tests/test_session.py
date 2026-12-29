"""When subtitles start and end, and how settings are kept."""
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

import fake_game  # noqa: F401  (finds the program)
from test_data import DATA, load

from absolutesubs import config, programs, words
from absolutesubs.overlay import Overlay, parse_key
from absolutesubs.session import Ear, GameFollower, Log, listener
from absolutesubs.tray import Sessions, Tray
from absolutesubs.window import installed


class Following(unittest.TestCase):
    def test_the_game_is_closed(self):
        pid = [None]
        f = GameFollower(lambda: pid[0], 0.0, gone=6.0, never_came=900.0)
        self.assertFalse(f.over(800.0))              # not started yet
        pid[0] = 5
        self.assertFalse(f.over(899.0))
        pid[0] = None
        self.assertFalse(f.over(904.0))              # maybe it is being restarted
        self.assertTrue(f.over(906.0))

    def test_the_game_never_came(self):
        f = GameFollower(lambda: None, 0.0, never_came=900.0)
        self.assertFalse(f.over(899.0))
        self.assertTrue(f.over(901.0))

    def test_one_session_for_each_game(self):
        pid, code, begun = [None], [None], []

        def begin(game):
            begun.append(pid[0])
            code[0] = None
            return types.SimpleNamespace(poll=lambda: code[0])

        s = Sessions(lambda: {"a.exe": pid[0]} if pid[0] else {}, begin)
        self.assertFalse(s.look())
        pid[0] = 10
        self.assertTrue(s.look())
        self.assertFalse(s.look())
        code[0] = 1                                  # it broke: said once, and not tried again for this game
        self.assertTrue(s.look())
        self.assertTrue(s.failed)
        self.assertFalse(s.look())
        self.assertEqual(begun, [10])
        pid[0] = 11                                  # the game was started anew
        self.assertTrue(s.look())
        self.assertFalse(s.failed)
        code[0] = 0
        self.assertTrue(s.look())
        self.assertFalse(s.failed)
        self.assertEqual(begun, [10, 11])

    def test_both_games_at_once(self):
        """Somebody who goes from one game to the other has subtitles in both."""
        games, codes, begun = {"genshinimpact.exe": 10}, {}, []

        def begin(game):
            begun.append(game)
            codes[game] = None
            return types.SimpleNamespace(poll=lambda: codes[game], terminate=lambda: codes.update({game: 1}))

        s = Sessions(lambda: dict(games), begin)
        self.assertTrue(s.look())
        games["starrail.exe"] = 20                   # while the first one stays open
        self.assertTrue(s.look())
        self.assertEqual((begun, list(s.running)), (["genshinimpact.exe", "starrail.exe"],) * 2)
        del games["genshinimpact.exe"]
        self.assertFalse(s.look())
        codes["genshinimpact.exe"] = 0
        self.assertTrue(s.look())
        self.assertEqual(list(s.running), ["starrail.exe"])
        games["genshinimpact.exe"] = 11
        self.assertTrue(s.look())
        self.assertEqual(sorted(s.running), ["genshinimpact.exe", "starrail.exe"])
        s.end()
        self.assertEqual(set(codes.values()), {1})


class Looking(unittest.TestCase):
    """The icon looks for a game every two seconds, and reads the names of all programs only when they may be others."""

    def setUp(self):
        self.now, self.running, self.read = 100.0, [(4, "System", 200), (90, "explorer.exe", 80)], 0
        for name, value in (("_numbers", self.numbers), ("_with_names", self.names)):
            p = mock.patch.object(programs, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch("absolutesubs.programs.time.monotonic", lambda: self.now)
        p.start()
        self.addCleanup(p.stop)
        self.look = programs.Lookout(programs.GAMES)

    def numbers(self):
        return bytes(pid for pid, _, _ in self.running)

    def names(self, names):
        self.read += 1
        names = {n.lower() for n in names}
        return [(name.lower(), pid, threads) for pid, name, threads in self.running if name.lower() in names]

    def after(self, seconds=2.0):
        """(what it finds after so many seconds, how many times the names were read for it)"""
        self.now, self.read = self.now + seconds, 0
        return self.look(), self.read

    def test_a_game_is_found_at_the_next_look(self):
        self.assertEqual(self.after(), ({}, 1))
        self.assertEqual([self.after() for _ in range(4)], [({}, 0)] * 4)
        self.running.append((120, "StarRail.exe", 60))
        self.assertEqual(self.after(), ({"starrail.exe": 120}, 1))
        self.assertEqual(self.after(), ({"starrail.exe": 120}, 0))
        self.running.append((124, "notepad.exe", 5))
        self.assertEqual(self.after(), ({"starrail.exe": 120}, 1))
        del self.running[2]                                          # it is closed
        self.assertEqual(self.after(), ({}, 1))

    def test_a_game_that_is_just_being_started(self):
        """...has a single thread, as one that hangs after its end."""
        self.running.append((120, "GenshinImpact.exe", 1))
        self.assertEqual([self.after() for _ in range(3)], [({}, 1)] * 3)
        self.running[2] = (120, "GenshinImpact.exe", 40)
        self.assertEqual([self.after() for _ in range(2)], [({"genshinimpact.exe": 120}, 1), ({"genshinimpact.exe": 120}, 0)])

    def test_a_number_that_is_used_again(self):
        self.running.insert(1, (88, "launcher.exe", 9))
        self.after()
        del self.running[1]
        self.running.append((88, "GenshinImpact.exe", 40))           # all between two looks
        self.assertEqual(self.after(), ({"genshinimpact.exe": 88}, 1))

    def test_the_names_are_read_now_and_then_all_the_same(self):
        self.after()
        self.running[1] = (90, "StarRail.exe", 60)                   # (Windows doesn't do that)
        reads = [self.after()[1] for _ in range(20)]
        self.assertEqual(self.look.found, {"starrail.exe": 90})
        self.assertEqual((reads.index(1), sum(reads)), (4, 4))

    def test_where_windows_does_not_tell_the_numbers(self):
        with mock.patch.object(programs, "_numbers", lambda: None):
            self.assertEqual([self.after() for _ in range(3)], [({}, 1)] * 3)

    def test_the_icon_brings_nothing_it_does_not_need(self):
        """It is there all day."""
        look = ("import sys; sys.path.insert(0, sys.argv[1]); import absolutesubs.tray; "
                "print(*{m.split('.')[0] for m in sys.modules} & {'numpy', 'PIL', 'tkinter', 'urllib', 'ssl', 'hashlib'})")
        heavy = subprocess.run([sys.executable, "-c", look, config.PROGRAM], capture_output=True, text=True, check=True)
        self.assertEqual(heavy.stdout.split(), [])


class Language(unittest.TestCase):
    """Chosen in our settings, or else the one the game is set to, whenever that is changed."""

    def ear(self, chosen, game):
        ear = Ear.__new__(Ear)
        ear.cfg, ear.text = {"text_language": chosen}, "EN"
        ear.kind = types.SimpleNamespace(chosen_text=lambda: game[0])
        voices = types.SimpleNamespace(text_language="EN")
        voices.set_text = lambda language: setattr(voices, "text_language", language)
        ear.finder = types.SimpleNamespace(voices=voices)
        return ear

    def test_changed_in_the_game(self):
        game = ["EN"]
        ear = self.ear("", game)
        self.assertFalse(ear.new_language())
        game[0] = "RU"
        self.assertTrue(ear.new_language())
        self.assertEqual(ear.finder.voices.text_language, "RU")
        game[0] = None                               # Windows didn't tell this time
        self.assertFalse(ear.new_language())
        self.assertEqual(ear.finder.voices.text_language, "RU")

    def test_our_settings_come_first(self):
        ear = self.ear("DE", ["RU"])
        self.assertTrue(ear.new_language())
        self.assertEqual(ear.finder.voices.text_language, "DE")
        ear.cfg["text_language"] = ""                # as in the game again
        self.assertTrue(ear.new_language())
        self.assertEqual(ear.finder.voices.text_language, "RU")

    def test_noticed_while_playing(self):
        """Without the settings window: the listener looks by itself."""
        game, clock, stop, state = ["EN"], [100.0], mock.Mock(), {"game_active": True}
        ear = self.ear("", game)
        ear.listen, ear.close, ear.ready = lambda: None, lambda: None, lambda: True
        rounds = []

        def wait(_):
            rounds.append(ear.text)
            clock[0] += 1.0
            if len(rounds) == 2:
                game[0] = "JP"

        ear.source = types.SimpleNamespace(wait=wait)
        stop.is_set = lambda: len(rounds) >= 8
        cfg = {"text_language": "", "print_debug": False}
        with mock.patch("absolutesubs.session.Ear", return_value=ear), \
                mock.patch("absolutesubs.session.time.monotonic", lambda: clock[0]), \
                mock.patch("absolutesubs.session.find_font", lambda cfg, exe, language: f"{language}.ttf"):
            listener(cfg, "GenshinImpact.exe", mock.Mock(), stop, state)
        self.assertEqual(rounds, ["EN"] * 4 + ["JP"] * 4)
        self.assertEqual((state["text"], state["font"]), ("JP", "JP.ttf"))


class Words(unittest.TestCase):
    """What the program itself says, in all languages of the games."""

    def test_every_language_has_them_all(self):
        self.assertEqual(list(words.WORDS), list(words.LANGUAGES))
        for language, w in words.WORDS.items():
            with self.subTest(language):
                self.assertEqual(list(w), list(words.EN))
                self.assertEqual([k for k in w if not w[k] or w[k] != w[k].strip()], [])
                self.assertEqual([(k, w[k].count("{}")) for k in w if "{" in w[k] or "}" in w[k]], [("new", 1)])
                self.assertEqual([(k, w[k].count("\n")) for k in w if "\n" in w[k]], [("hello", 1)])
                self.assertIn(config.DEFAULTS["off_key"], w["hello"])
                self.assertNotEqual(parse_key(config.DEFAULTS["off_key"])[0], 0)       # (a key by itself: see config.py)
                self.assertIn("Windows", w["windows"])
                if os.path.isdir(DATA):
                    self.assertEqual(w["nickname_hint"], load("genshin", language)["player"])
                # so much Windows takes for a notice: its title, and its text
                self.assertLess(max(len(w[k]) for k in ("wait", "on")), 64)
                self.assertLess(max(len(w[k]) for k in ("hint", "failed")), 256)

    def in_windows(self, number):
        with mock.patch.object(sys, "platform", "win32"), mock.patch("ctypes.windll", create=True) as windll:
            windll.kernel32.GetUserDefaultUILanguage.return_value = number
            return words.of_windows()

    def test_the_language_of_windows(self):
        for language, numbers in (
                ("EN", (0x0409, 0x0809)), ("RU", (0x0419,)), ("DE", (0x0407, 0x0C07, 0x0807)), ("FR", (0x040C, 0x0C0C)),
                ("ES", (0x0C0A, 0x080A, 0x540A)), ("PT", (0x0416, 0x0816)), ("IT", (0x0410,)), ("TR", (0x041F,)),
                ("ID", (0x0421,)), ("TH", (0x041E,)), ("VI", (0x042A,)), ("KR", (0x0412,)), ("JP", (0x0411,)),
                ("CHS", (0x0804, 0x1004)), ("CHT", (0x0404, 0x0C04, 0x1404)),
                ("EN", (0x0415, 0x0422, 0x043E, 0x0004, 0))):                  # those we haven't got
            for number in numbers:
                with self.subTest(language, number=hex(number)):
                    self.assertEqual(self.in_windows(number), words.WORDS[language])

    def test_a_missing_word_is_english(self):
        with mock.patch.dict(words.DE):
            del words.DE["size"]
            w = self.in_windows(0x0407)
        self.assertEqual((w["size"], w["quit"]), ("Size", "Beenden"))
        self.assertEqual(words.of(None), words.EN)

    def test_chosen_in_the_settings_window(self):
        with mock.patch("absolutesubs.words.language", return_value="RU"):                # (the one of Windows)
            for chosen, there in (("JP", "JP"), ("EN", "EN"), ("", "RU"), (None, "RU"), ("Klingon", "RU")):
                with self.subTest(chosen):
                    self.assertEqual(words.chosen({"window_language": chosen}), there)
            self.assertEqual(words.chosen({}), "RU")
            with mock.patch("absolutesubs.config.load", return_value={"window_language": "KR"}):
                self.assertEqual(words.of_program(), words.WORDS["KR"])
        self.assertEqual(config.DEFAULTS["window_language"], "")

    def test_the_icon_follows(self):
        """...within the two seconds between two looks for a game, or when its menu is opened."""
        icon = Tray.__new__(Tray)
        icon.words, icon.changed, at, now = words.EN, 1, [1], [words.EN]
        with mock.patch("absolutesubs.config.changed_at", lambda: at[0]), \
                mock.patch("absolutesubs.words.of_program", side_effect=lambda: now[0]) as read:
            self.assertFalse(icon._other_words())
            self.assertEqual(read.call_count, 0)                        # the file isn't read unless it was written
            at[0], now[0] = 2, words.JP
            self.assertTrue(icon._other_words())
            self.assertEqual(icon.words, words.JP)
            self.assertFalse(icon._other_words())
            at[0] = 3                                                   # something else was changed
            self.assertFalse(icon._other_words())

    def test_said_in_the_language_of_the_texts(self):
        out, rounds = mock.Mock(), iter((False, False, True))
        known = iter((False, True, True))            # not before it is true
        ear = types.SimpleNamespace(text="DE", listen=lambda: None, close=lambda: None, new_language=lambda: False,
                                    ready=lambda: next(known),
                                    source=types.SimpleNamespace(wait=lambda _: None))
        with mock.patch("absolutesubs.session.Ear", return_value=ear), mock.patch("builtins.print"):
            listener({"print_debug": False}, "GenshinImpact.exe", out, mock.Mock(is_set=lambda: next(rounds)),
                     {"game_active": True, "game_pid": 1})
        self.assertEqual([c.args[0]["text"] for c in out.put.call_args_list], [words.DE["in_game_on"]])       # once
        o = Overlay.__new__(Overlay)
        o.off, o.state = False, {"text": "KR"}
        for key in ("in_game_off", "in_game_on"):
            o._turn_off()
            self.assertEqual([i["text"] for i in o.items], [words.KR[key]])


class Installed(unittest.TestCase):
    def test_the_games_file(self):
        with tempfile.TemporaryDirectory() as d:
            folders = [os.path.join(d, x) for x in ("nowhere", "Star Rail Games", "Genshin Impact game")]
            for f, exe in zip(folders[1:], ("StarRail.exe", "GenshinImpact.exe")):
                os.makedirs(f)
                open(os.path.join(f, exe), "w").close()
            self.assertEqual(installed("GenshinImpact.exe", folders), os.path.join(folders[2], "GenshinImpact.exe"))
            self.assertIsNone(installed("YuanShen.exe", folders))
            self.assertIsNone(installed("", folders))


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = os.path.join(tmp.name, "Absolute Subs")
        for name, value in (("USER", self.folder), ("FILE", os.path.join(self.folder, "config.json"))):
            p = mock.patch.object(config, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_only_changes_are_kept(self):
        self.assertEqual(config.load(), config.DEFAULTS)
        self.assertEqual(config.changed_at(), 0)
        config.save(nickname="Зоя", text_scale=1.2)
        config.save(text_scale=1.1)
        with open(config.FILE, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), {"nickname": "Зоя", "text_scale": 1.1})
        self.assertEqual(config.load(), dict(config.DEFAULTS, nickname="Зоя", text_scale=1.1))
        config.save("starrail", background=True)             # only in this game
        config.save("starrail", text_scale=1.3)
        self.assertEqual([(c["background"], c["text_scale"], c["nickname"]) for c in map(config.load, ("genshin", "starrail", None))],
                         [(False, 1.1, "Зоя"), (True, 1.3, "Зоя"), (False, 1.1, "Зоя")])
        config.save(games=["something else"])                # (whoever writes that into the file)
        self.assertFalse(config.load("starrail")["background"])
        config.save("starrail", background=True)
        self.assertTrue(config.load("starrail")["background"])
        self.assertGreater(config.changed_at(), 0)

    def test_a_broken_file_does_no_harm(self):
        os.makedirs(self.folder)
        with open(config.FILE, "w") as fh:
            fh.write("{ not json")
        with mock.patch("builtins.print"):
            self.assertEqual(config.load(), config.DEFAULTS)
        config.save(nickname="Zoe")
        self.assertEqual(config.load()["nickname"], "Zoe")

    def test_the_log_keeps_the_time_before(self):
        path = os.path.join(self.folder, "absolute-subs.log")
        for text in ("first", "second"):
            log = Log(path)
            print(text, file=log)
            log._file.close()
        with open(path) as new, open(path[:-4] + ".old.log") as old:
            self.assertRegex(new.read(), r"^\d\d:\d\d:\d\d  second\n$")
            self.assertRegex(old.read(), r"^\d\d:\d\d:\d\d  first\n$")


if __name__ == "__main__":
    unittest.main()
