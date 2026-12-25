"""Subtitles are drawn whole, where the games draw theirs, at every size of the game's picture."""
import os
import queue
import time
import unittest
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw
from test_data import DATA, load

from absolutesubs import config
from absolutesubs.fonts import find_font, has_letters
from absolutesubs.gamecheck import (CHECKS, INK, PAGES, PAPER, Icons, Page, _way_out, genshin_page, is_bright, is_fight,
                                    star_rail_page)
from absolutesubs.overlay import BASELINE, STRIP_TOP, Overlay, Turn, premultiplied, scale_of
from absolutesubs.starrail import LOOKS, PLACES
from absolutesubs.words import WORDS


def renderer(w=1920, h=1080, language="EN", game="genshin", **cfg):
    """as Overlay.place() makes it"""
    k = scale_of(w, h)
    top = max(0, int(h - STRIP_TOP * k))
    return LOOKS[game](dict(config.DEFAULTS, **cfg), find_font({}, None, language), w,
                       h - top, k, int(h - BASELINE * k + 0.5) - top)


def landscape(w, h):
    """Something to draw subtitles on: soft shapes, dark and bright."""
    rng = np.random.default_rng(3)
    small = Image.fromarray(rng.integers(0, 256, (9, 16, 3), dtype=np.uint8))
    return small.resize((w, h), Image.BICUBIC)


class Drawing(unittest.TestCase):
    def test_portions_hold_the_whole_line(self):
        for game in sorted(os.listdir(DATA)) if os.path.isdir(DATA) else ():
            for f in sorted(os.listdir(os.path.join(DATA, game))) if game != "index.json" else ():
                if f.startswith("lines"):
                    continue
                r, count = renderer(language=f[:-8], game=game), 0
                for text in load(game, f[:-8])["text"][::97]:
                    portions = r.chunks(text)
                    self.assertEqual("".join("".join(portions).split()), "".join(text.split()))
                    for p in portions:
                        rows = r.wrap(p)
                        count += len(rows)
                        self.assertLessEqual(len(rows), 2, p)
                        self.assertTrue(all(r.width(x) <= r.max_w for x in rows), rows)
                self.assertGreater(count, 60)

    def test_two_who_speak_in_turn(self):
        r = renderer()
        self.assertEqual(r.wrap("Clara: Hello.\nSvarog: Greetings."), ["Clara: Hello.", "Svarog: Greetings."])

    def test_what_we_say_ourselves(self):
        """It takes one row, and the font has its letters (that of Windows: the game's may be missing)."""
        for language, w in WORDS.items():
            font, said = find_font({}, None, language), (w["in_game_on"], w["in_game_off"])
            self.assertTrue(not font or has_letters(font, "".join(said) + w["sample_who"] + w["sample"]), language)
            for game in LOOKS:
                for size in ((1920, 1080), (1280, 720)):
                    r = renderer(*size, language, game)
                    self.assertEqual([r.rows({"text": x}) for x in said], [[x] for x in said])
        font = find_font({}, None)
        self.assertFalse(font and has_letters(font, "字幕"))

    def test_a_word_wider_than_a_row(self):
        r = renderer()
        for text in ("W" * 200, "one " + "W" * 200 + " two"):
            rows = r.wrap(text)
            self.assertEqual("".join(rows).replace(" ", ""), text.replace(" ", ""))
            self.assertTrue(all(r.width(x) <= r.max_w for x in rows))

    def test_it_stays_in_its_place(self):
        """The same picture at every size, and nothing cut off at its edges."""
        item = {"speaker": "Amber Fox", "text": "A line that is long enough to be broken into two rows, as many of them are, "
                                                "because the characters like to talk."}
        for look, extra in (("genshin", {}), ("starrail", {}), ("starrail", {"battle": True})):
            with self.subTest(look, **extra):
                self.check_place(look, dict(item, **extra))

    def check_place(self, look, item):
        middles = []
        for w, h in ((1920, 1080), (1280, 720), (2560, 1440), (3840, 2160), (2560, 1080), (1920, 1200), (1024, 768)):
            r = renderer(w, h, game=look)
            a = np.asarray(r.render([item]))[..., 3]
            self.assertEqual(a.shape, (r.H, w))
            ys, xs = np.nonzero(a > 60)
            self.assertGreater(len(ys), 500)
            self.assertGreater(ys.min(), 0)
            self.assertLess(ys.max(), r.H - 1)
            self.assertLess(abs((xs.min() + xs.max()) / 2 - w / 2), 3)
            k = scale_of(w, h)
            from_bottom = (h - (max(0, int(h - STRIP_TOP * k)) + (ys.min() + ys.max()) / 2)) / k
            middles.append(from_bottom)
        self.assertLess(max(middles) - min(middles), 6)

    def rows_drawn(self, r, **item):
        """The rows of pixels a subtitle takes, in a game 1080 pixels high."""
        a = np.asarray(r.render([dict({"speaker": "Amber Fox"}, **item)]))[..., 3]
        rows = np.flatnonzero((a > 60).any(axis=1)) + 1080 - STRIP_TOP
        return rows[0], rows[-1]

    def test_star_rail_writes_in_three_places(self):
        """In a battle above the party, in the world lower, on a page above the team or below the buttons."""
        r, long = renderer(game="starrail"), "A line that needs more than a single row. " * 3
        one, more = (self.rows_drawn(r, text=t, battle=True) for t in ("Hello there!", long))
        self.assertAlmostEqual(one[1], more[1], delta=6)       # the last row stays; from 728 on is the sign of a shield
        self.assertTrue(560 < more[0] < one[0] and max(one[1], more[1]) < 726, (one, more))
        one, more = (self.rows_drawn(r, text=t) for t in ("Hello there!", long))
        self.assertEqual(one[0], more[0])
        self.assertTrue(770 < one[0] < 785 and 840 < one[1] < 850 and 870 < more[1] < 920, (one, more))
        for text in ("Short.", long, long * 2, "Clara: Hello.\nSvarog: Greetings."):          # (the buttons end at 1012)
            for bright in (True, False):
                top, bottom = self.rows_drawn(r, text=text, page=True, bright=bright)
                self.assertTrue(1014 < top and bottom < 1078, (text, top, bottom))
                self.assertAlmostEqual((top + bottom) / 2, 1048, delta=4)
                # above the team: our window stands at the top of the picture then
                top, bottom = (y - 1080 + STRIP_TOP for y in self.rows_drawn(r, text=text, page=True, team=True, bright=bright))
                self.assertTrue(106 < top and bottom < 172, (text, top, bottom))
        dark, light = (np.asarray(r.render([{"text": long, "page": True, "bright": b}])).astype(int) for b in (True, False))
        self.assertLess(dark[dark[..., 3] > 250][:, :3].max(), 60)
        self.assertGreater(light[light[..., 3] > 250][:, :3].max(), 250)

    def test_star_rail_divides_only_what_is_very_long(self):
        r = renderer(game="starrail")
        text = "You expect me to waste time indulging in a mindless brawl at a critical moment like this? Don't be ridiculous."
        for item in ({"battle": True}, {}, {"page": True}):
            self.assertEqual(r.portions(dict(item, text=text)), [text])
            for p in r.portions(dict(item, text=text * 4)):
                self.assertLessEqual(len(r.rows(dict(item, text=p))), 2 if "page" in item else 3)
        self.assertEqual(r.rows({"page": True, "text": text}), [text])
        self.assertEqual(len(r.rows({"page": True, "text": text + " And that is all."})), 1)       # in smaller letters
        rows = r.rows({"page": True, "text": text + " And that is all I have to say about it, whoever may ask."})
        self.assertEqual(len(rows), 2)
        self.assertLess(abs(len(rows[0]) - len(rows[1])), 16, rows)         # no lonely word below

    def test_the_name_stays_where_it_is(self):
        """...while a long line goes on: its last portion may be shorter than the others."""
        for game, extra, count in (("genshin", {}, 4), ("starrail", {"battle": True}, 3), ("starrail", {}, 3)):
            r, long = renderer(game=game), "A portion that takes two rows. " * count        # (in the middle of the picture)
            self.assertEqual(len(r.rows(dict(extra, text=long))), 2)
            tops = {self.rows_drawn(r, text=t, rows=2, **extra)[0] for t in ("A short end.", long)}
            self.assertEqual(len(tops), 1, (game, extra, tops))

    def test_from_one_picture_to_the_next(self):
        r = renderer()
        old, new = (premultiplied(r.render([{"speaker": "Amber Fox", "text": t, "rows": 1}])) for t in ("One two three", "Four five"))
        turn, name = Turn(old, new, 0.2, 10.0), None
        for t in (10.0, 10.05, 10.1, 10.15, 10.19):
            part, over = turn.at(t)
            self.assertFalse(over)
            self.assertTrue((part[turn.same] == turn.last[turn.same]).all())
            name = part[turn.same][..., 3].sum()
        self.assertGreater(name, 10000)              # the name was there all the time
        part, over = turn.at(10.21)
        whole = old.copy()
        whole[turn.part] = part
        self.assertTrue(over and (whole == new).all())

    def test_the_pages_of_the_menus(self):
        for w, h in ((1920, 1080), (2560, 1440), (3840, 2160), (2560, 1080), (1280, 720)):
            with self.subTest(w=w, h=h):
                k = scale_of(w, h)
                plain = np.asarray(landscape(w, h).convert("RGB")).copy() // 2
                signs = [np.asarray(Image.fromarray(s.astype(np.uint8)).resize((round(48 * k),) * 2)) for s in _way_out()]

                def page(a):
                    return star_rail_page(lambda b: a[b[1]:b[3], b[0]:b[2]], w, h, k)

                def with_sign(sign, x=57.7, y=66.3, bright=1.0):
                    a, m = plain.copy(), len(sign)
                    top, left = round(y * k) - m // 2, w - round(x * k) - m // 2
                    sign = (sign * bright).astype(np.uint8)
                    a[top:top + m, left:left + m] = np.maximum(a[top:top + m, left:left + m], sign[..., None])
                    return a

                self.assertIsNone(page(plain))
                shown = []
                for n, sign in enumerate(signs * 2):
                    a = with_sign(sign)
                    a[round(60 * k):round(80 * k), round((120 + 60 * (n // 2)) * k):round((240 + 30 * (n // 2)) * k)] = 250
                    shown.append(page(a))
                    self.assertFalse(is_bright(lambda b: a[b[1]:b[3], b[0]:b[2]], w, h, k))
                    a[h - round(68 * k):] = 215
                    self.assertTrue(is_bright(lambda b: a[b[1]:b[3], b[0]:b[2]], w, h, k))
                    a[h - round(68 * k):, w // 2:w // 2 + w // 5] = 40                        # somebody's coat
                    self.assertFalse(is_bright(lambda b: a[b[1]:b[3], b[0]:b[2]], w, h, k))
                self.assertTrue(all(p.here and not p.silent for p in shown))
                self.assertTrue(shown[0].same(shown[1]))
                self.assertFalse(shown[0].same(shown[2]))
                for sign in signs:                                   # while the page comes down
                    self.assertFalse(page(with_sign(sign, y=44)).here)
                behind_esc = page(with_sign(signs[0], x=52, y=48))
                self.assertTrue(behind_esc.silent and behind_esc.here)

    def test_it_notices_genshins_pages(self):
        """The round button that closes a page, in either corner. Not a sheet of the same paper, nor the bare world."""
        for w, h in ((1920, 1080), (2560, 1440), (3840, 2160), (2560, 1080)):
            with self.subTest(w=w, h=h):
                k = scale_of(w, h)
                plain = np.asarray(landscape(w, h).convert("RGB"))

                def page(a):
                    return genshin_page(lambda b: a[b[1]:b[3], b[0]:b[2]], w, h, k)

                self.assertIsNone(page(plain))
                for x in (47.75 * k, w - 77.25 * k):
                    im, y = Image.fromarray(plain), 47.75 * k
                    d = ImageDraw.Draw(im)
                    d.ellipse((x - 23 * k, y - 23 * k, x + 23 * k, y + 23 * k), fill=tuple(PAPER))
                    self.assertIsNone(page(np.asarray(im)))
                    for sign in (-1, 1):
                        d.line((x - 13 * k, y - 13 * k * sign, x + 13 * k, y + 13 * k * sign), fill=tuple(INK), width=round(6 * k))
                    close = page(np.asarray(im))
                    d.ellipse((x - 23 * k, y - 23 * k, x + 23 * k, y + 23 * k), fill=tuple(PAPER))
                    d.arc((x - 12 * k, y - 12 * k, x + 12 * k, y + 12 * k), 200, 110, fill=tuple(INK), width=round(6 * k))
                    back = page(np.asarray(im))
                    self.assertTrue(close.same(close) and back.same(back))
                    self.assertFalse(close.same(back))

    def test_what_may_be_seen_on_a_page(self):
        class Open:
            headed, here, silent = False, True, False

            def same(self, other):
                return other is self

        o, one, another, esc = object.__new__(Overlay), Open(), Open(), Open()
        esc.silent, o.icons, o.turns, o.scene, o.pointer = True, Icons(), False, False, True
        world, team, fight, idle = ({"team": team, "page": False, "battle": battle, "seen_on": on}
                                    for team, battle, on in ((False, False, None), (True, False, None),
                                                             (False, True, None), (False, False, one)))
        o.which_page = PAGES["genshin"]
        for o.page, o.leaving, o.icons.icons, seen in (
                (None, False, 1, (True, True, True, False)),
                (None, True, 1, (False, True, True, False)),        # a menu is about to open
                (None, False, None, (False, True, True, False)),    # ...no: some other part of the game
                (None, False, 1, (True, True, True, False)),
                (one, False, 1, (False, True, False, True)),        # Genshin's newcomers speak there
                (None, False, 1, (True, True, True, False)),
                (another, False, 1, (False, False, False, False)),
                (esc, False, 1, (False, False, False, False))):
            self.assertEqual(tuple(map(o._at_home, (world, team, fight, idle))), seen)
        self.assertTrue(o._at_home({"notice": True}))

    def test_the_icons_may_go_for_something_else(self):
        """...than a menu. In Star Rail's world somebody is struck: what they say with a technique stays. In Genshin
        somebody's great moment is shown: what is said then stays, too."""
        o, now = object.__new__(Overlay), time.monotonic()
        o.icons, o.leaving, o.page = Icons(), True, None
        for game, loud, o.scene, o.pointer, gone, came, seen in (
                ("starrail", True, False, False, 0.1, 1, False),        # a menu
                ("starrail", True, True, False, 0.1, 1, True),          # a battle begins
                ("starrail", True, False, True, 0.5, 0.2, False),       # said when they had gone...
                ("starrail", True, False, True, 1.0, 0.2, True),        # ...and no menu has come
                ("starrail", False, True, False, 0.1, 1, False),
                ("genshin", False, False, False, 0.1, 1, False),        # a menu
                ("genshin", False, False, False, 0.5, 0.2, True),       # the words of a great moment
                ("genshin", False, True, False, 0.1, 1, True),
                ("genshin", False, True, True, 0.1, 1, False)):         # it was a menu after all
            o.which_page, o.turns, o.icons.gone_since = PAGES[game], game == "starrail", now - gone
            line = {"team": False, "page": False, "battle": False, "loud": loud, "shown_at": now - came}
            with self.subTest(game, loud=loud, scene=o.scene, pointer=o.pointer, gone=gone, came=came):
                self.assertEqual(o._at_home(line), seen)
        for light, begins in ((40, False), (250, True), (3, True)):
            for w, h in ((1280, 720), (3840, 2160)):
                a = np.full((h, w, 3), 90, np.uint8)
                a[h // 4:h * 2 // 3, w // 4:w * 2 // 3] = light
                self.assertEqual(is_fight(lambda b: a[b[1]:b[3], b[0]:b[2]], w, h, scale_of(w, h)), begins)

    def test_it_notices_the_icons_going(self):
        """Star Rail and Genshin take the icons at the top right away before a page of the menus comes."""
        for w, h in ((1280, 720), (1920, 1080), (3840, 2160)):
            with self.subTest(w=w, h=h):
                k, icons = scale_of(w, h), Icons()
                x0, y0, x1, y1 = Icons.region(w, h, k)

                def shot(there, shift):
                    im = Image.fromarray(np.roll(np.asarray(landscape(w, h).convert("RGB")), shift, axis=1))
                    d = ImageDraw.Draw(im)
                    for i in range(7 * there):
                        x, y = w - (78 + 82 * i) * k, 47 * k
                        d.ellipse((x - 17 * k, y - 17 * k, x + 17 * k, y + 17 * k), outline=(245, 245, 245), width=round(4 * k))
                    return np.asarray(im)[y0:y1, x0:x1]

                for i in range(20):                                       # the camera turns, the icons stay
                    self.assertFalse(icons.gone(shot(True, 40 * i), k, 0.1 * i, True))
                self.assertTrue(icons.gone(shot(False, 760), k, 2.0, True))
                self.assertFalse(icons.cut)
                self.assertTrue(icons.gone(shot(False, 800), k, 9.0, True))       # a menu may stay open
                self.assertFalse(icons.gone(shot(True, 800), k, 9.1, True))
                self.assertTrue(icons.gone(shot(False, 800), k, 9.2, False))
                self.assertFalse(icons.gone(shot(False, 800), k, 11.0, False))    # another part of the game
                for i in range(3):
                    self.assertFalse(icons.gone(shot(True, 0), k, 12 + i, False))
                self.assertTrue(icons.gone(shot(False, 1000), k, 15, False) and icons.cut)       # another scene

    def test_what_is_over_behind_a_menu_does_not_come_back(self):
        o, now = object.__new__(Overlay), [100.0]
        o.cfg = dict(config.DEFAULTS, print_debug=False)
        o.inbox, o.keys_pressed, o.state, o.watch = queue.Queue(), queue.Queue(), {"game_active": True}, None
        o.hwnd, o.layer, o.page, o.leaving, o.turns, o.off, o.hushed = None, None, None, False, False, False, False
        o.which_page, o.icons, o.items, o.renderer = PAGES["genshin"], mock.Mock(icons=1), [], renderer()
        o.next_check = o.next_look = o.next_settings = o.next_page = float("inf")
        o.alpha = o.target_alpha = o.game_busy_until = o.stepped = 0.0
        o._redraw = o._stand = mock.Mock()
        o.y, o.k = 0, 1.0

        def go_on(seconds):
            for _ in range(round(seconds * 100)):
                now[0] += 0.01
                o._step()
            return len(o.items), o.alpha

        with mock.patch("absolutesubs.overlay.time.monotonic", lambda: now[0]):
            for over in (True, False):                      # is it said to its end while the menu is open?
                with self.subTest(over=over):
                    line = {"text": "Show them.", "speaker": "Danica", "team": False, "page": False, "battle": False}
                    o._receive(dict(line, start_at=now[0], est=1.0, done=False), now[0])
                    o.state["voice_at"] = now[0]
                    self.assertEqual(go_on(0.3), (1, 255.0))
                    o.page = Page(None, False, silent=True)
                    self.assertEqual(go_on(0.3), (1, 0.0))
                    if over:
                        o._receive({"status": "done", "text": "Show them.", "voice_end": now[0]}, now[0])
                    self.assertEqual(go_on(0.3), (int(not over), 0.0))
                    o.page = None
                    self.assertEqual(go_on(0.3), (0, 0.0) if over else (1, 255.0))
                    o.items = []

    def test_another_window_comes_to_the_front(self):
        """Ours is gone at once, and what was over by then isn't there when the user comes back."""
        o, now, front = object.__new__(Overlay), [100.0], [(7, (0, 0, 1920, 1080))]
        o.cfg = dict(config.DEFAULTS, print_debug=False)
        o.inbox, o.keys_pressed, o.state = queue.Queue(), queue.Queue(), {"game_active": True}
        o.watch = mock.Mock(look=lambda: front[0], closed=lambda: False)
        o.hwnd, o.layer, o.page, o.leaving, o.turns, o.off, o.hushed = None, mock.Mock(turn=None), None, False, False, False, False
        o.which_page, o.icons, o.items, o.renderer, o.rect = None, mock.Mock(icons=1), [], renderer(), (0, 0, 1920, 1080)
        o.next_check = o.next_settings = o.next_page = float("inf")
        o.next_look = o.alpha = o.target_alpha = o.game_busy_until = o.stepped = 0.0
        o._redraw = o._stand = mock.Mock()

        def go_on(seconds):
            for _ in range(round(seconds * 100)):
                now[0] += 0.01
                o._step()
            return len(o.items), o.alpha

        with mock.patch("absolutesubs.overlay.time.monotonic", lambda: now[0]):
            line = {"text": "Day draws near.", "speaker": "Anastasya", "team": False, "page": False, "battle": False}
            o.inbox.put(dict(line, start_at=now[0], est=1.0, done=False))
            o.state["voice_at"] = now[0]
            self.assertEqual(go_on(0.3), (1, 255.0))
            front[0] = None
            self.assertEqual(go_on(0.06), (0, 0.0))
            o.layer.blend.assert_called_with(0)
            self.assertEqual((o.state["game_active"], o.state["left"]), (False, 1))
            o.inbox.put({"status": "done", "text": "Day draws near.", "voice_end": now[0]})
            go_on(2.0)
            front[0] = (7, (0, 0, 1920, 1080))
            self.assertEqual(go_on(3.0), (0, 0.0))
            self.assertTrue(o.state["game_active"])

    def test_nobody_tells_that_it_is_over(self):
        """The finder always does. But a subtitle mustn't stay for ever if it doesn't."""
        o = object.__new__(Overlay)
        o.cfg, o.state = dict(config.DEFAULTS), {"voice_at": time.monotonic() - 5}
        item = {"text": "Hello", "start_at": 0.0, "shown_at": 0.0}
        self.assertEqual(o._expiry(item), float("inf"))
        now = time.monotonic()
        o.state["voice_at"] -= 2
        self.assertLess(o._expiry(item), now)

    def test_a_breath_of_shadow_in_star_rails_battles(self):
        """Behind the letters and nowhere else, and so light that one hardly sees it."""
        item = {"speaker": "Odette", "text": "It's all right, I'm here."}
        for game, battle, there in (("starrail", True, True), ("starrail", False, False), ("genshin", True, False)):
            a = np.asarray(renderer(game=game).render([dict(item, battle=battle)])).astype(int)
            faint = (a[..., 3] > 25) & (a[..., :3].max(axis=2) == 0)
            self.assertEqual(faint.sum() > 3000, there, (game, battle, faint.sum()))
            if there:
                self.assertLess(a[..., 3][faint].max(), 100)
                rows, columns = (np.flatnonzero(faint.any(axis=n)) for n in (1, 0))
                self.assertLess(rows[-1] - rows[0], 110)
                self.assertLess(columns[-1] - columns[0], renderer(game=game).width(item["text"]) + 60)

    def test_a_strip_behind_the_words_only_if_wished_for(self):
        for game in ("genshin", "starrail"):
            item = {"speaker": "Odette", "text": "It's all right, I'm here.", "battle": True}
            plain, dark = (np.asarray(renderer(game=game, background=b).render([item])) for b in (False, True))
            letters = plain[..., 3] == 255
            self.assertLessEqual(np.abs(plain[letters].astype(int) - dark[letters]).max(), 1)
            self.assertGreater((dark[..., 3] > 100).mean(), 5 * (plain[..., 3] > 100).mean())
            self.assertFalse(dark[0].any() or dark[-1].any() or dark[:, 0].any() or dark[:, -1].any())

    def test_it_notices_the_games_own_subtitles(self):
        """What the games draw looks like ours: it must be seen there, and nothing where there is none."""
        fight, world = {"speaker": "Amber Fox", "battle": True}, {"speaker": "Amber Fox"}
        for w, h in ((1920, 1080), (2560, 1440), (3840, 2160), (2560, 1080)):
            for game, item, here in (("genshin", world, None), ("starrail", fight, True), ("starrail", world, False),
                                     ("starrail", {}, False)):
                with self.subTest(game, w=w, h=h, item=item):
                    r, picture = renderer(w, h, game=game), landscape(w, h)

                    def talks(fight=None):
                        a = np.asarray(picture.convert("RGB"))
                        return CHECKS[game](lambda b: a[b[1]:b[3], b[0]:b[2]], w, h, scale_of(w, h), fight)

                    self.assertEqual(talks(), 0)
                    picture = picture.convert("RGBA")
                    # (in a battle ours are a little higher, and have a breath of shadow behind them)
                    with mock.patch.dict(PLACES, battle=(*PLACES["battle"][:3], -164)), mock.patch.object(type(r), "HAZED", ()):
                        picture.alpha_composite(r.render([dict(item, text="Is this really how they talk?")]),
                                                (0, max(0, int(h - STRIP_TOP * scale_of(w, h)))))
                    self.assertEqual((talks(), talks(here)), (2 if item else 1,) * 2)
                    if here is not None:
                        self.assertEqual(talks(not here), 0)

    def test_what_the_user_may_change(self):
        item = [{"speaker": "Amber Fox", "text": "Hello there!"}]
        size = [np.count_nonzero(np.asarray(renderer(text_scale=s).render(item))[..., 3] > 60) for s in (0.7, 1.0, 1.6)]
        self.assertLess(size[0] * 1.5, size[1])
        self.assertLess(size[1] * 1.8, size[2])
        without = np.asarray(renderer(show_speaker=False).render(item))[..., 3]
        self.assertLess(np.count_nonzero(without > 60), size[1] * 0.7)
        self.assertFalse(np.asarray(renderer().render([])).any())


class MakingWay(unittest.TestCase):
    """Ours and what the game writes itself are never there together."""

    def setUp(self):
        self.o = o = object.__new__(Overlay)
        o.cfg = dict(config.DEFAULTS, print_debug=False)
        o.hwnd, o.hidden_from_capture, o.layer, o.covered, o.game_busy_until = 1, True, mock.Mock(), 0.0, 0.0
        o.next_check, o.alpha, o.target_alpha, o.items = 0.0, 255.0, 255.0, [{"text": "Hello", "battle": True}]
        o._redraw, o._stand = mock.Mock(), mock.Mock()
        self.game, self.fights = 0, []
        o._game_writes = lambda fight: self.fights.append(fight) or self.game

    def look(self, now, game, coming=None):
        self.game = game
        self.o._make_way(now, coming)

    def seen(self):
        return len(self.o.items), self.o.alpha, self.o.hushed

    def test_at_once(self):
        self.look(10.0, 0)
        self.assertEqual(self.seen(), (1, 255.0, False))
        self.look(10.1, 2)
        self.assertEqual(self.seen(), (1, 0.0, True))                            # out of sight at once
        self.o.layer.blend.assert_called_with(0)
        self.look(10.2, 2)
        self.assertEqual(self.o.items, [])                                       # and gone
        self.assertGreater(self.o.game_busy_until, 12.0)

    def test_what_only_looks_like_it(self):
        """The numbers of a fight: a flash changes nothing, but a text without a name is one all the same."""
        self.look(10.0, 1)
        self.look(10.01, 1)                                                      # (another line has come just then)
        self.assertEqual(self.seen(), (1, 255.0, False))
        self.look(10.1, 0)
        self.assertEqual((self.seen(), self.o.covered, self.o.game_busy_until), ((1, 255.0, False), 0.0, 0.0))
        self.look(11.0, 1)
        self.look(11.1, 1)
        self.assertEqual(self.seen(), (1, 0.0, True))
        self.look(11.2, 1)
        self.assertEqual(self.o.items, [])

    def test_a_line_that_comes_then(self):
        """It waits for a second look."""
        for there in (1, 2):
            self.o.items, line = [], {"text": "Hello", "battle": False}
            self.look(10.0 * there, there, line)
            self.assertTrue(self.o.hushed)
            self.o.items = [line]
            self.look(10.0 * there + 0.1, 0)
            self.assertFalse(self.o.hushed)
        self.assertEqual(self.fights, [False] * 4)

    def test_nothing_of_ours_is_there(self):
        """The numbers of a fight must not keep the next line away."""
        self.o.items = []
        for t, there in ((10.0, 1), (10.25, 1), (10.5, 0), (10.75, 1)):
            self.look(t, there)
        self.assertEqual((self.o.game_busy_until, set(self.fights)), (0.0, {None}))
        self.look(11.2, 1)
        self.assertGreater(self.o.game_busy_until, 13.0)

    def test_last_words_and_pages_stay(self):
        for item in ({"falls": True}, {"page": True}):
            self.o.items, self.o.alpha = [dict(item, text="Hello")], 255.0
            self.look(20.0, 2)
            self.look(20.2, 2)
            self.assertEqual((self.seen(), self.o.covered), ((1, 255.0, False), 0.0), item)


if __name__ == "__main__":
    unittest.main()
