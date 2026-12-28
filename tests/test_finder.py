"""A made-up fight: lines over music and noise, cut off by one another."""
import itertools
import os
import queue
import tempfile
import time
import types
import unittest
from unittest import mock

import fake_game
import numpy as np

from absolutesubs import config, finder
from absolutesubs.native import SR, voice
from absolutesubs.overlay import Overlay
from absolutesubs.voices import GAMES


class Finding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        exe, data, _ = fake_game.genshin(cls.tmp.name)
        cls.voices = GAMES[os.path.basename(exe).lower()][1](exe, data, "EN", "Japanese")
        cls.clock = [1000.0]
        cls.real = finder.time
        finder.time = types.SimpleNamespace(monotonic=lambda: cls.clock[0], sleep=time.sleep, perf_counter=lambda: 0.0)

    @classmethod
    def tearDownClass(cls):
        finder.time = cls.real
        cls.voices.close()
        cls.tmp.cleanup()

    cfg = {}

    def line(self, i):
        return voice(self.voices.read(i))[0]

    def play(self, x, party=(0, 1), state=None, then=lambda t: None, told=lambda m: None):
        """[(when, message)] for 8 kHz sound. then(seconds): what else happens; told: gets each message at once"""
        self.clock[0], out = 1000.0, []

        def emit(messages):
            for m in messages:
                out.append((self.clock[0] - 1000, m))
                told(m)

        f = finder.Finder(self.voices, emit,
                          {"nickname": "", **self.cfg}, state, background=False)
        f.set_party(party)
        f.learn_everybody()
        k = SR // 100
        for n, a in enumerate(range(0, len(x), k)):
            self.clock[0] += k / SR
            then(self.clock[0] - 1000)
            f.hear(x[a:a + k], self.clock[0])
            if n % 24 == 0:
                f._found.extend(f.look_at_everybody(n % 48 == 0))
        return out

    def noise(self, seconds, loud=0.02):
        x = np.random.default_rng(1).standard_normal(int(seconds * SR)).astype(np.float32)
        return np.convolve(x, np.ones(5) / 5, "same").astype(np.float32) * loud

    def test_lines_are_found_at_once(self):
        ids = [i for i, l in enumerate(self.voices.lines) if l["field"] and l["who"] < 2 and not l["long"]]
        x, starts = self.noise(3 + 3 * len(ids)), []
        for k, i in enumerate(ids):
            h, at = self.line(i) * 0.3, int((1 + 3 * k) * SR)
            x[at:at + len(h)] += h
            starts.append(at / SR)
        shown = [(t, m) for t, m in self.play(x) if "speaker" in m]
        self.assertEqual([m["text"] for _, m in shown], [self.voices.lines[i]["text"] for i in ids])
        late = [t - s for (t, _), s in zip(shown, starts)]
        self.assertLess(np.median(late), 0.3)

    def test_a_newcomer_is_recognised(self):
        i = next(i for i, l in enumerate(self.voices.lines) if l["who"] == 3 and l["long"])
        x, h = self.noise(7), self.line(i) * 0.3
        x[SR:SR + len(h)] += h
        self.assertEqual([m["speaker"] for _, m in self.play(x) if "speaker" in m], ["Dusty Owl"])

    def test_a_newcomer_begins_the_battle(self):
        """A technique is drowned at first, and whoever says it may not have spoken yet: everybody's techniques are
        looked for so often that no look at everybody is needed."""
        i = next(i for i, l in enumerate(self.voices.lines) if l["who"] == 3 and l["long"])
        x, h = self.noise(7), self.line(i) * 0.3
        x[SR:SR + len(h)] += h
        x[SR:SR + SR // 2] = self.noise(0.5, 0.5)
        try:
            self.voices.lines[i]["loud"] = True
            self.clock[0], out = 1000.0, []
            f = finder.Finder(self.voices, out.extend, {"nickname": ""}, background=False)
            f.set_party((0, 1))
            f.learn_everybody()
            self.assertEqual({k for k, _ in f.loud[1]}, {i})
            for a in range(0, len(x), SR // 100):
                self.clock[0] += 0.01
                f.hear(x[a:a + SR // 100], self.clock[0])
                if out and "at" not in locals():
                    at = self.clock[0] - 1000
            self.assertEqual([m["speaker"] for m in out if "speaker" in m], ["Dusty Owl"])
            self.assertLess(at, 2.6)
        finally:
            self.voices.lines[i]["loud"] = False

    def test_cut_off_and_going_on(self):
        i = next(i for i, l in enumerate(self.voices.lines) if l["who"] == 0 and l["long"])
        x, h = self.noise(12), self.line(i) * 0.3
        cut = int(1.6 * SR)
        x[SR:SR + cut] += h[:cut]                 # a menu is opened...
        x[6 * SR:6 * SR + len(h) - cut] += h[cut:]     # ...and closed
        out = [("cut" if m.get("status") == "cut" else "shown" if "speaker" in m else "over", t) for t, m in self.play(x)]
        self.assertEqual([k for k, _ in out], ["shown", "cut", "shown", "over"])
        self.assertLess(out[1][1], 1 + 1.6 + 1.0)
        self.assertGreater(out[2][1], 6.0)

    def test_away_for_a_moment(self):
        """The user goes to another window while somebody speaks: nothing is told then; back again, what is still being
        said is shown once more, and what is over isn't. However short it was."""
        i = next(i for i, l in enumerate(self.voices.lines) if l["who"] == 0 and l["long"])
        h = self.line(i) * 0.3
        x, end = self.noise(8), 1 + len(h) / SR
        x[SR:SR + len(h)] += h
        for away, back, shown in ((1.8, 2.3, 2), (1.8, 1.81, 2), (1.8, end + 0.5, 1), (1.8, end - 0.4, 1)):
            with self.subTest(away=away, back=back):
                state = {"game_active": True}

                def then(t):
                    if state["game_active"] and away <= t < back:
                        state.update(game_active=False, left=1)
                    elif t >= back:
                        state.update(game_active=True, left=1)

                out = [(t, m) for t, m in self.play(x, state=state, then=then) if "speaker" in m]
                self.assertEqual(len(out), shown)
                self.assertFalse([t for t, _ in out if away <= t < back])
                if shown == 2:
                    self.assertLess(out[1][0], back + 0.1)

    def test_turned_on_while_somebody_speaks(self):
        """With the key: what is still being said then appears, whether it began before they were turned off or after;
        what is over doesn't."""
        i = next(i for i, l in enumerate(self.voices.lines) if l["who"] == 0 and l["long"])
        h, text = self.line(i) * 0.3, self.voices.lines[i]["text"]
        x, end = self.noise(8), 1 + len(h) / SR
        x[SR:SR + len(h)] += h
        for off, on, comes in ((0.5, 2.0, True), (1.8, 2.0, True), (0.5, end + 0.5, False)):
            with self.subTest(off=off, on=on):
                o = object.__new__(Overlay)
                o.cfg, o.state = dict(config.DEFAULTS, print_debug=False), {"game_active": True}
                o.inbox, o.keys_pressed, o.watch = queue.Queue(), queue.Queue(), None
                o.hwnd = o.layer = o.page = o.which_page = None
                o.leaving = o.turns = o.off = o.hushed = False
                o.items, o._redraw, o._stand = [], mock.Mock(), mock.Mock()
                o.renderer = mock.Mock(portions=lambda sub: [sub["text"]])
                o.next_check = o.next_look = o.next_settings = o.next_page = float("inf")
                o.alpha = o.target_alpha = o.game_busy_until = o.stepped = 0.0
                seen, keys = [], [off, on]

                def then(t):
                    if keys and t >= keys[0]:
                        keys.pop(0)
                        o.keys_pressed.put("off")
                    o._step()
                    if any(item["text"] == text for item in o.items):
                        seen.append(t)

                with mock.patch("absolutesubs.overlay.time", finder.time):
                    self.play(x, state=o.state, then=then, told=o.inbox.put)
                self.assertFalse([t for t in seen if off <= t < on])
                after = [t for t in seen if t >= on]
                self.assertEqual(bool(after), comes)
                if comes:
                    self.assertLess(after[0], on + 0.1)

    def test_a_silent_game_loses_some_silence(self):
        """Windows sends nothing while the game is silent: after a pause the line may go on a little too early."""
        i = next(i for i, l in enumerate(self.voices.lines) if l["who"] == 0 and l["long"])
        h = self.line(i) * 0.3
        for early in (400, -400, 800):
            x, half = self.noise(8), len(h) // 2
            x[SR:SR + half] += h[:half]
            x[SR + half - early:][:len(h) - half] += h[half:]
            out = ["cut" if m.get("status") == "cut" else "shown" if "speaker" in m else "over" for _, m in self.play(x)]
            self.assertEqual(out, ["shown", "over"], early)

    def test_only_what_may_be_said_there(self):
        """On a page of a menu, or elsewhere: looked for by themselves."""
        lines, old = self.voices.lines, [dict(l) for l in self.voices.lines]
        try:
            for i, l in enumerate(lines):
                l["page"] = i % 2 == 1
            f = finder.Finder(self.voices, lambda m: None, {"nickname": ""}, background=False)
            f.learn_everybody()
            self.assertEqual([page for page, *_ in f.everybody], [False, True])
            i = next(i for i, l in enumerate(lines) if l["field"] and l["long"] and not l["page"])
            f.hear(self.noise(1))
            f.hear(self.line(i)[:int(0.8 * SR)] * 0.3)
            self.assertIn(i, [k for k, _ in f.look_at_everybody(page=False)])
            self.assertIn(i, [k for k, _ in f.look_at_everybody()])
            self.assertNotIn(i, [k for k, _ in f.look_at_everybody(page=True)])
        finally:
            for l, was in zip(lines, old):
                l.update(was)

    def test_the_same_words_recorded_twice(self):
        """A part of a line that the game also has by itself: the line that is being said stays."""
        lines, read = self.voices.lines, self.voices.read
        whole = next(i for i, l in enumerate(lines) if l["who"] == 0 and l["long"])
        part = next(i for i, l in enumerate(lines) if l["who"] == 0 and l["field"] and not l["long"])
        x = np.concatenate([self.noise(1), self.line(whole) * 0.3, self.noise(1)])
        try:
            lines[part]["skip"] = 1.2                      # it is heard from here on in the whole one
            self.voices.read = lambda i: read(whole if i == part else i)
            shown = [(round(t, 1), m["text"]) for t, m in self.play(x) if "speaker" in m]
            self.assertEqual([t for _, t in shown], [lines[whole]["text"]], shown)
        finally:
            lines[part]["skip"], self.voices.read = 0.0, read

    def test_a_line_and_its_parts(self):
        """Some lines the game has whole and also in two parts, and for fast battles it plays the parts: the words don't
        change back and forth."""
        lines, read, decode = self.voices.lines, self.voices.read, finder.voice
        mine = [i for i, l in enumerate(lines) if l["who"] == 0 and l["field"]]
        whole = next(i for i in mine if lines[i]["long"])
        first, second = [i for i in mine if not lines[i]["long"]][:2]
        h, was = self.line(whole), {i: lines[i]["text"] for i in (whole, first, second)}
        cut = next(a for a in range(SR, 2 * SR, 80) if np.abs(h[a:a + 160]).max() > 0.05)
        sounds = {first: h[:cut], second: h[cut:]}
        try:
            for i, text in ((whole, "Wake up. The night is over!"), (first, "Wake up."), (second, "The night is over!")):
                lines[i]["text"] = text
            self.voices.read = lambda i: i if i in sounds else read(i)
            finder.voice = lambda f, s=None: (sounds[f][:s and int(s * SR)], len(sounds[f])) if f in sounds else decode(f, s)
            for pause in (0.0, 0.1, 0.4):
                x, at = self.noise(3 + len(h) / SR), SR
                for i in (first, second):
                    x[at:at + len(sounds[i])] += sounds[i] * 0.3
                    at += len(sounds[i]) + int(pause * SR)
                shown = [text for text, _ in itertools.groupby(m["text"] for _, m in self.play(x) if "speaker" in m)]
                self.assertIn(shown, ([lines[whole]["text"]], [lines[first]["text"], lines[second]["text"]]), pause)
        finally:
            self.voices.read, finder.voice = read, decode
            for i, text in was.items():
                lines[i]["text"] = text

    def test_several_say_it_together(self):
        """The words stay, the names follow one another."""
        lines = self.voices.lines
        one, other = (next(i for i, l in enumerate(lines) if l["who"] == w and l["field"] and l["title"] == "Burst") for w in (0, 1))
        was = lines[other]["text"]
        x, a, b = self.noise(6), self.line(one) * 0.3, self.line(other) * 0.3
        x[SR:SR + len(a)] += a
        x[SR + 1500:SR + 1500 + len(b)] += b
        try:
            lines[other]["text"] = lines[one]["text"]
            shown = [(m["speaker"], m["text"]) for _, m in self.play(x) if "speaker" in m]
            self.assertEqual(shown, [(self.voices.names[w], lines[one]["text"]) for w in (0, 1)])
        finally:
            lines[other]["text"] = was

    def test_somebody_at_their_side(self):
        """Two in the game's list are one character there, and still two who may speak at once."""
        lines = self.voices.lines
        one, other = [i for i, l in enumerate(lines) if l["who"] == 0 and l["field"] and not l["long"]][:2]
        a, b = self.line(one) * 0.3, self.line(other) * 0.3
        x = self.noise(6)
        x[SR:SR + len(a)] += a
        x[SR + 4000:SR + 4000 + len(b)] += b
        was = lines[other]["speaker"]
        try:
            lines[other]["speaker"] = "Robot"
            shown = [(m["speaker"], m["text"]) for _, m in self.play(x) if "speaker" in m]
            self.assertEqual(shown[:2], [(self.voices.names[0], lines[one]["text"]), ("Robot", lines[other]["text"])])
        finally:
            lines[other]["speaker"] = was

    def test_an_enemy_waits(self):
        """What a character says isn't taken away by an enemy who speaks at the same time."""
        lines = self.voices.lines
        long = next(i for i, l in enumerate(lines) if l["who"] == 0 and l["long"])
        foe = next(i for i, l in enumerate(lines) if l["who"] == 1 and l["long"])
        a, b = self.line(long) * 0.3, self.line(foe) * 0.3
        try:
            lines[foe]["foe"], self.voices.BOSSES_FIRST = True, False
            for first, then in ((long, foe), (foe, long)):
                x = self.noise(9)
                for i, at in ((first, SR), (then, SR + SR // 2 * 3)):
                    h = a if i == long else b
                    x[at:at + len(h)] += h
                shown = [(round(t, 1), m["text"]) for t, m in self.play(x) if "speaker" in m]
                self.assertEqual([t for _, t in shown], [lines[first]["text"], lines[then]["text"]], shown)
                self.assertEqual(shown[1][0] > 4, then == foe, shown)          # after the character, or at once
        finally:
            lines[foe]["foe"] = False
            del self.voices.BOSSES_FIRST

    def test_a_boss_among_shouts(self):
        """In Genshin the characters shout all the time: what a boss says can be read all the same."""
        lines = self.voices.lines
        boss = next(i for i, l in enumerate(lines) if l["who"] == 1 and l["long"])
        cries = [i for i, l in enumerate(lines) if l["who"] == 0 and l["field"] and not l["long"]][:4]
        x, b = self.noise(12), self.line(boss) * 0.3
        x[2 * SR:2 * SR + len(b)] += b
        for n, i in enumerate(cries):
            h, at = self.line(i) * 0.3, int((1.8 + 1.4 * n) * SR)
            x[at:at + len(h)] += h
        try:
            lines[boss]["foe"] = True
            shown = [(round(t, 1), m["text"]) for t, m in self.play(x) if "speaker" in m]
        finally:
            lines[boss]["foe"] = False
        texts = [t for _, t in shown]
        self.assertEqual(texts[:2], [lines[cries[0]]["text"], lines[boss]["text"]], shown)
        self.assertTrue(0.6 <= shown[1][0] - shown[0][0] <= 1.0, shown)                  # the shout is seen for a moment
        self.assertGreater(shown[2][0] - shown[1][0], 0.4 + len(lines[boss]["text"]) / 17 - 0.1, shown)
        # a short one is over before it can be read
        boss, cry = cries[0], next(i for i, l in enumerate(lines) if l["who"] == 1 and l["long"])
        x, b, h = self.noise(8), self.line(boss) * 0.3, self.line(cry) * 0.3
        x[SR:SR + len(b)] += b
        x[SR + len(b):SR + len(b) + len(h)] += h
        try:
            lines[boss]["foe"] = True
            shown = [(round(t, 1), m["text"]) for t, m in self.play(x) if "speaker" in m]
        finally:
            lines[boss]["foe"] = False
        self.assertEqual([t for _, t in shown], [lines[boss]["text"], lines[cry]["text"]], shown)
        self.assertGreater(shown[1][0] - shown[0][0], 0.4 + len(lines[boss]["text"]) / 17 - 0.1, shown)

    def test_ordinary_enemies(self):
        """Many may shout at once: none of them takes the place of what is to be read, and they can be turned off."""
        lines = self.voices.lines
        mine, one, other = (next(i for i, l in enumerate(lines) if l["who"] == w and l["long"]) for w in (0, 1, 2))
        a, b, c = (self.line(i) * 0.3 for i in (mine, one, other))
        x = self.noise(14)
        for at, h in ((1.0, b), (1.6, c), (7.0, a), (7.8, b)):
            x[int(at * SR):int(at * SR) + len(h)] += h
        try:
            for i in (one, other):
                lines[i].update(foe=True, minor=True)
            shown = [m["text"] for _, m in self.play(x, (0, 1, 2)) if "speaker" in m]
            self.assertEqual(shown, [lines[one]["text"], lines[mine]["text"]])
            self.cfg = {"ordinary_enemies": False}
            self.assertEqual([m["text"] for _, m in self.play(x, (0, 1, 2)) if "speaker" in m], [lines[mine]["text"]])
        finally:
            self.cfg = {}
            for i in (one, other):
                lines[i].update(foe=False, minor=False)

    def test_enemies_do_not_push_the_team_out(self):
        lines = self.voices.lines
        f = finder.Finder(self.voices, lambda m: None, {"nickname": ""}, background=False)
        old = [dict(l) for l in lines]
        try:
            for l in lines:
                l["foe"] = l["who"] > 0
            f.set_party([0])
            for w in (1, 2, 3, 4, 3, 1):
                f._is_here(w)
            self.assertEqual(f.party, [1, 3, 4, 0])
        finally:
            for l, was in zip(lines, old):
                l.update(was)

    def test_words_that_begin_later(self):
        """While standing idle somebody may first do something."""
        i = next(i for i, l in enumerate(self.voices.lines) if l["who"] == 0 and l["long"])
        whole = self.line(i)
        try:
            self.voices.lines[i]["skip"] = 1.5
            f = finder.Finder(self.voices, lambda m: None, {"nickname": ""}, background=False)
            self.assertAlmostEqual(f.whole(i)[1], len(whole) - 1.5 * SR, delta=0.3 * SR)
            x = np.concatenate([self.noise(1), whole * 0.3, self.noise(1)])
            shown = [t for t, m in self.play(x) if "speaker" in m]
            self.assertEqual(len(shown), 1)
            self.assertAlmostEqual(shown[0], 2.5, delta=0.6)
        finally:
            self.voices.lines[i]["skip"] = 0.0

    def test_files_that_begin_with_silence(self):
        """What counts is when the words begin."""
        i = next(i for i, l in enumerate(self.voices.lines) if l["who"] > 1 and l["field"] and not l["long"])     # (a newcomer)
        read, words = self.voices.read, np.frombuffer(self.voices.read(i)[44:], "<i2") / 32767
        silent = fake_game.wav(np.concatenate([np.zeros(int(1.3 * fake_game.RATE)), words]))
        x = np.concatenate([self.noise(1), self.line(i) * 0.3, self.noise(1)])
        try:
            self.voices.read = lambda n: silent if n == i else read(n)
            shown = [(t, m["text"]) for t, m in self.play(x) if "speaker" in m]
            self.assertEqual([t for _, t in shown], [self.voices.lines[i]["text"]])
            self.assertLess(shown[0][0], 1.7)
        finally:
            self.voices.read = read

    def test_strangers_stay_strangers(self):
        x = self.noise(20)
        for k in range(8):
            h = fake_game.speech(900 + k, 1.8)[::6] * 0.3
            x[int((1 + 2.3 * k) * SR):][:len(h)] += h
        self.assertEqual([m["text"] for _, m in self.play(x) if "speaker" in m], [])

    def test_the_player_is_called_by_name(self):
        i = next(i for i, l in enumerate(self.voices.lines) if l["player"] and l["field"])
        f = finder.Finder(self.voices, lambda m: None, {"nickname": ""}, background=False)
        self.assertEqual(f.name(i), "Traveler")
        f.cfg["nickname"] = "Zoe"
        self.assertEqual(f.name(i), "Zoe")


if __name__ == "__main__":
    unittest.main()
