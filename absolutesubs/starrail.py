"""Draws subtitles the way Honkai: Star Rail does what is said while the player goes on playing: the name in gold
between two short lines, the text in white under it. Where it stands and how large it is depends on where it is said:

battle   in a fight, above the party
world    out in the world, lower and a little larger, as when somebody speaks while one is running about; on the page
         about a character, too, but without the name, which that page has already
page     where a team is put together and in the other menus the game never writes what is said. Whoever has just
         been chosen speaks, so there is no name, only one row where nothing else is: in the sky above the team, on
         the other pages in the margin below the buttons; in the game's dark letters where the page is bright

Measured on recordings and screenshots of the game at 1920x1080 and 2560x1440. It writes with whole pixels: the
size of the letters and every step of the pen are rounded, whatever the resolution, so ours are too. The letters'
edges, the brown outline of the name and the soft shadow were fitted like Genshin's (render.py).
"""
import math

import numpy as np
from PIL import Image, ImageDraw

from .render import Renderer, _px

LINE = 1.227                            # from row to row, in letter sizes
# place: (size of the letters, longest row, most rows, baseline of the first row from the renderer's anchor, which
#         is 176 px from the bottom). In a battle: of the last row, and 24 px higher than the game's own, clear of the
#         round sign that shows the team's shield from 728 px below the top on
PLACES = {"battle": (24, 700, 3, -188), "world": (26, 724, 3, -62)}
NAMELESS = -119                         # ...of a text without a name above it, out in the world
# the name: its size, how far its baseline is above the text's, the lines beside it above its baseline, and the
# distance from the middle to the ring at their ends
NAMES = {"battle": (26, 44, 7.1, 355.9), "world": (28, 44, 8.4, 367.9)}
NAME_RGB = (236, 221, 160)
# The lines beside the name end in a dot near it and in a ring at the other end
RULE_RGB, RULE_ALPHA = (222, 203, 165), 0.67
RING, RING_WIDTH, RING_ALPHA = 3.5, 1.2, 0.55
DOT_GAP, DOT, DOT_ALPHA = 13.0, 2.1, 0.62
# On a page: the middle of the text, above the team from the top of the picture, elsewhere from the anchor (34 px above
# the bottom; the buttons end 68 px above it), how far it stays from the sides (in the left corner is the player's
# number), and the letters: at first, at least, most in two rows
TEAM_MIDDLE, PAGE_MIDDLE, PAGE_SIDE, PAGE_SIZES = 137, 142, 210, (26, 22, 28)
CAPITAL = 0.73                          # the height of a capital letter

TEXT_STYLE = dict(shift=0.0, e=-0.17, aa=1.25, a1=0.32, r1=1.50, w1=2.30, c1=(34, 33, 35),
                  a2=0.61, r2=-0.36, w2=2.12, dx=1.59, dy=1.70, c2=(4, 5, 2))
NAME_STYLE = dict(shift=0.0, e=-0.18, aa=1.10, a1=0.76, r1=1.04, w1=1.44, c1=(59, 43, 30),
                  a2=0.90, r2=0.0, w2=3.0, dx=1.15, dy=1.07, c2=(50, 41, 21))
CLEARER_TEXT = dict(TEXT_STYLE, a1=0.70, r1=2.00, w1=2.20, c1=(30, 30, 34), a2=0.70, r2=0.4, w2=3.2)   # on a page
DARK_TEXT, DARK_RGB = dict(TEXT_STYLE, a1=0.0, a2=0.0), (32, 37, 41)        # as the game's own words beside the buttons


class StarRailRenderer(Renderer):
    SIZE = {**{f"{p} text": x[0] for p, x in PLACES.items()}, **{f"{p} name": x[0] for p, x in NAMES.items()}}
    STYLE = {f"{p} {what}": style for p in PLACES for what, style in (("text", TEXT_STYLE), ("name", NAME_STYLE))}
    MAX_W, NUDGE = PLACES["battle"][1], 0.0
    HAZED = "battle text", "battle name"                 # a fight there is all flashes, and full of words of its own

    @staticmethod
    def _pixels(size):
        return max(6, _px(size))

    def _advance(self, ch, kind):
        if "em" not in self._big:
            self._big["em"] = self._load(self.font_path, 1000)
        return _px(self._big["em"].getlength(ch) * self.size[kind] / 1000)

    def _pen(self, width):
        return math.floor(self.cx - width / 2)

    def _fill(self, kind, rows, top, bottom):
        colour = DARK_RGB if kind.endswith("dark") else NAME_RGB if kind.endswith("name") else (255, 255, 255)
        return np.broadcast_to(np.array(colour) / 255.0, (len(rows), 1, 3))

    # ---------- where it is said ----------
    @staticmethod
    def place(item):
        return "battle" if item.get("battle") else "page" if item.get("page") else "world"

    def _there(self, place, function, *args):
        """function(*args) with the letters and the rows of that place."""
        return self._with(f"{place} text", min(PLACES[place][1] * self.k, self.W - 80 * self.game_k), function, *args)

    def _with(self, kind, longest, function, *args):
        usual = self.max_w, self.plain
        self.max_w, self.plain = longest, kind
        try:
            return function(*args)
        finally:
            self.max_w, self.plain = usual

    plain = "battle text"

    def width(self, text, kind=None):
        return super().width(text, kind or self.plain)

    def rows(self, item, text=None):
        place, text = self.place(item), item["text"] if text is None else text
        return self._on_page(item, text)[1] if place == "page" else self._there(place, self.wrap, text)

    def _letters(self, size, bright):
        """The kind of the letters of this size (in pixels) on a page."""
        kind = f"page {size}{' dark' if bright else ''}"
        if kind not in self.size:
            self.size[kind], self.fonts[kind] = size, self._load(self.font_path, size)
            self.STYLE = {**self.STYLE, kind: DARK_TEXT if bright else CLEARER_TEXT}
        return kind

    def _on_page(self, item, text):
        """(the kind of the letters, the rows): one row, in smaller letters if need be; else two about as long."""
        text, longest = text.replace("\n", "   "), self.W - 2 * PAGE_SIDE * self.game_k
        usual, least, most = (_px(PAGE_SIZES[0] * self.k), _px(PAGE_SIZES[1] * self.k), _px(PAGE_SIZES[2] * self.game_k))
        for size in range(usual, least - 1, -1):
            kind = self._letters(size, item.get("bright"))
            if self.width(text, kind) <= longest:
                return kind, [text]
        kind = self._letters(min(least, most), item.get("bright"))
        return kind, self._with(kind, longest, self._even, text, 2)

    def _even(self, text, count):
        longest = self.max_w
        for part in range(100 // count, 101, 2):
            self.max_w = longest * part / 100
            rows = self.wrap(text)
            if len(rows) <= count:
                return rows
        self.max_w = longest
        return self.wrap(text)

    def portions(self, item):
        place, text = self.place(item), item["text"]
        if place != "page":
            return self._there(place, self.chunks, text, PLACES[place][2])
        kind, rows = self._on_page(item, text)
        return [text] if len(rows) <= 2 else self._with(kind, self.W - 2 * PAGE_SIDE * self.game_k, self.chunks, text, 2)

    def layout(self, items):
        """Text runs and rules for the items (the newest at the game's place, older ones above it)."""
        k, runs, rules, top = self.k, [], [], None
        for item in reversed(items):
            place = self.place(item)
            if place == "page":
                kind, rows = self._on_page(item, item["text"])
                size, step = self.size[kind], _px(LINE * self.size[kind])
                middle = (TEAM_MIDDLE * self.game_k if item.get("team") else self.anchor + PAGE_MIDDLE * self.game_k)
                first = _px(middle + (CAPITAL * size - (len(rows) - 1) * step) / 2)
                return [(kind, row, first + i * step) for i, row in enumerate(rows)], []
            rows, size = self.rows(item), self.size[f"{place} text"]
            step, more = _px(LINE * size), max(len(rows), item.get("rows", 1)) - 1
            name = item.get("speaker") if self.cfg["show_speaker"] else ""
            down = PLACES[place][3] if name or place == "battle" or item.get("seen_on") else NAMELESS
            first = top - _px(10 * k) - more * step if top is not None else \
                self.anchor + _px(down * self.game_k) - (more * step if place == "battle" else 0)
            runs += [(f"{place} text", row, first + i * step) for i, row in enumerate(rows)]
            top = first - size
            if name:
                kind, (size, up, rule_up, ring_at) = f"{place} name", NAMES[place]
                line = first - _px(up * k)
                runs.append((kind, name, line))
                rules.append((line - rule_up * k, ring_at * k, self.width(name, kind) / 2))
                top = line - self.size[kind]
            if top < 0:
                break
        return runs, rules

    # ---------- what is drawn besides the letters ----------
    def _rule(self, canvas, y, reach, half_name):
        """The two lines beside a name: they begin with a dot near it, and end in a ring."""
        k, s = self.k, 4
        thick = max(1, _px(k))
        y = math.floor(y - thick / 2 + 0.5) + thick / 2                     # the line covers whole rows of pixels
        half_h = int(math.ceil(5 * k)) + 2
        top = int(math.floor(y)) - half_h
        big = Image.new("L", (int(reach + (RING + 1) * k + 2) * s, (2 * half_h + 1) * s), 0)
        d, m = ImageDraw.Draw(big), (y - top) * s

        def disc(x, r, alpha):
            r *= k
            d.ellipse([(x - r) * s, m - r * s, (x + r) * s - 1, m + r * s - 1], fill=round(255 * alpha))

        near = half_name + DOT_GAP * k
        if reach - near > 2 * RING * k:
            d.rectangle([near * s, m - thick * s / 2, (reach - RING * k) * s, m + thick * s / 2 - 1],
                        fill=round(255 * RULE_ALPHA))
            disc(near, DOT, max(DOT_ALPHA, RULE_ALPHA))
        disc(reach, RING, RING_ALPHA)
        disc(reach, RING - RING_WIDTH, 0)
        right = big.resize((big.width // s, big.height // s), Image.BOX)
        for x, part in ((int(self.cx), right), (int(self.cx) - right.width, right.transpose(Image.FLIP_LEFT_RIGHT))):
            strip = Image.new("RGBA", part.size, RULE_RGB + (0,))
            strip.putalpha(part)
            canvas.alpha_composite(strip, (max(0, x), max(0, top)), (max(0, -x), max(0, -top)))


LOOKS = {"genshin": Renderer, "starrail": StarRailRenderer}
