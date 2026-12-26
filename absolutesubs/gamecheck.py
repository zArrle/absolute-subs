"""Is the game drawing its own subtitle right now? Looks for a row of its text, in Genshin also for its gold rule.

Genshin's rule is a 2 px line of amber (255,192,0) at ~45% opacity, centred on the screen,
somewhere between 0.75 and 0.81 of the screen height depending on the number of lines.
For every row we compare the pixels with what that rule would look like over the
pixels just above and below it, so bright snow, dark caves or golden sunsets don't fool it.
"""
from functools import lru_cache

import numpy as np

RULE_RGB = np.array([255.0, 192.0, 0.0])
RULE_ALPHA = 0.45


def region(w, h, k):
    """Where the rule can be, in a game picture of w x h pixels whose text is drawn at scale k."""
    return int(w / 2 - 40 * k), int(h - 275 * k), int(w / 2 + 40 * k), int(h - 200 * k)


def has_rule(strip, tol=30.0, need=0.8):
    """strip: HxWx3 array grabbed from region(). True if a game rule is in it."""
    visible, ok = False, True
    for c in (2, 0, 1):                           # (blue first: most of the time it alone tells that there is none)
        a = np.asarray(strip)[..., c].astype(np.float32)
        bg = (a[:-9] + a[8:-1]) / 2.0             # what is just above and below the line, for every row it may be in
        expected = RULE_ALPHA * RULE_RGB[c] + (1 - RULE_ALPHA) * bg
        ok &= (np.abs(a[3:-6] - expected) < tol) & (np.abs(a[4:-5] - expected) < tol)
        if not ok.any():
            return False
        visible |= np.abs(RULE_RGB[c] - bg) > 50
    seen, right = np.count_nonzero(visible, axis=1), np.count_nonzero(ok & visible, axis=1)
    return bool(((seen / visible.shape[1] >= 0.5) & (right / np.maximum(seen, 1) >= need)).any())


# ---------- the game's subtitle text itself (also when there is no name and no rule) ----------
class Rows:
    """The rows a game writes its subtitles in, at 1080p."""

    def __init__(self, baselines, capitals, colour, dark=150, half=490, full=0.45, line=None):
        self.baselines = baselines           # where the text may stand
        self.capitals = capitals             # how high the capitals are
        self.colour = colour                 # tells which pixels are letters, by their red, green and blue
        self.dark = dark                     # how dark it is just beside the letters, at most
        self.top, self.bottom = baselines[0] - capitals - 14, baselines[-1] + 15     # the part looked at
        self.half = half                     # ...and half its width
        self.full = full                     # the fullest row of pixels goes through at least so much of the letters
        self.line = line                     # so far above the baseline a line runs on both sides of a name

    def region(self, w, h, k):
        return (int(w / 2 - self.half * k), int(h - (1080 - self.top) * k), int(w / 2 + self.half * k),
                int(h - (1080 - self.bottom) * k))


def _warm_white(r, g, b):
    return (r >= 225) & (g >= 218) & (b >= 200) & (r >= b - 4)


def _white(r, g, b):
    return np.minimum(np.minimum(r, g), b) >= 215


def _gold(r, g, b):
    return (r >= 190) & (g >= 165) & (b >= 90) & (r - b >= 35) & (r >= g)


# Genshin: one row at 904, two at 887/921, three at 870/904/938...
GENSHIN = Rows((853, 870, 887, 904, 921, 938, 955), 19, _warm_white, dark=100, full=0.0)
# Star Rail: the name and the first row of the text always stand at the same height. The name is there at once,
# the text is written letter by letter. (in a fight?, the name, the text)
_name, _said = dict(colour=_gold, half=370, full=0.4), dict(colour=_white, half=370)
STAR_RAIL = ((True, Rows((696,), 19, line=7.1, **_name), Rows((740,), 18, **_said)),       # said in a battle
             (False, Rows((798,), 20, line=8.4, **_name), Rows((842,), 19, **_said)),      # ...while one is running about
             (False, None, Rows((785,), 19, **_said)),                                     # ...by the character oneself
             (False, Rows((833,), 26, _gold), Rows((883,), 19, _white)),                   # in a conversation
             (None, None, Rows((1021,), 19, _white)))                                      # in a scene


def text_region(w, h, k):
    return GENSHIN.region(w, h, k)


def _near(mask, r):
    """True within r pixels (to the sides, up and down) of a True pixel."""
    out = np.pad(mask, r)
    for a in (out, out.T):
        reach = 1                                 # every pixel knows of so many, itself and those after it
        while reach < 2 * r + 1:
            step = min(reach, 2 * r + 1 - reach)
            a[:-step] |= a[step:]
            reach += step
    return out[:mask.shape[0], :mask.shape[1]]


def has_text(img, k, rows=GENSHIN):
    """img: HxWx3 grabbed from rows.region(). True if a line of the game's subtitle text is there:
    letters with something dark around them, centred, on one of the game's text baselines."""
    img = np.asarray(img)
    h, w = img.shape[:2]

    def colours(part):
        return (part[..., c].astype(np.int16) for c in range(3))

    maybe = []                             # (most of the time hardly anything there has the colour of the letters)
    for base in rows.baselines:
        y1, y0 = int((base - rows.top - 3) * k), int((base - rows.top - rows.capitals + 5) * k)
        if 0 <= y0 and y1 <= h and np.count_nonzero(rows.colour(*colours(img[y0:y1])).any(axis=0)) >= 20 * k:
            maybe.append((base, y0, y1))
    if not maybe:
        return False
    r, g, b = colours(img)
    dark = (r <= rows.dark) & (g <= rows.dark) & (b <= rows.dark)
    letters = rows.colour(r, g, b) & _near(dark, max(1, int(round(3 * k))))
    cx = w / 2.0
    for base, y0, y1 in maybe:
        row = letters[y0:y1]
        if rows.line:
            at = int((base - rows.top - rows.line) * k) - y0
            row = np.concatenate([row[:max(0, at - 1)], row[at + max(2, int(round(k)) + 1):]])
        cols = row.any(axis=0)
        xs = np.flatnonzero(cols)
        if len(xs) < 20 * k or np.count_nonzero(row, axis=1).max() < rows.full * len(xs):
            continue
        x0, x1 = xs[0], xs[-1]
        width = x1 - x0 + 1
        if abs((x0 + x1) / 2.0 - cx) > 0.12 * width + 30 * k:
            continue                       # the game centres its text
        fill = len(xs) / width
        runs = int(np.count_nonzero(np.diff(cols[x0:x1 + 1].astype(np.int8)) == 1)) + 1
        if not (0.3 <= fill <= 0.95 and runs >= max(3, 0.6 * width / (14 * k))):
            continue
        # a line of text has clear space above its capitals (below the rule, or between lines);
        # a character model or scenery doesn't stop there
        g0, g1 = int((base - rows.top - rows.capitals - 12) * k), int((base - rows.top - rows.capitals - 4) * k)
        b0, b1 = int((base - rows.top + 8) * k), int((base - rows.top + 13) * k)
        if g0 < 0 or b1 > h or width < 90 * k:
            continue
        above = letters[g0:g1, x0:x1 + 1].any(axis=0).sum()
        below = letters[b0:b1, x0:x1 + 1].any(axis=0).sum()
        if above <= 0.35 * len(xs) and below <= 0.35 * len(xs):
            return True
    return False


# ---------- each game ----------
# Is the game writing something itself? 2: surely; 1: it looks like it (numbers and notices of a fight may, for a
# moment); 0: no. grab: gives what is on a part (x0, y0, x1, y1) of the game's picture of w x h pixels, good until the
# next time; k: its scale; fight: only what it writes in battles (True), or only what it writes elsewhere (False)
def genshin(grab, w, h, k, fight=None):
    r, t = region(w, h, k), text_region(w, h, k)
    box = max(0, min(r[0], t[0])), max(0, min(r[1], t[1])), min(w, max(r[2], t[2])), min(h, max(r[3], t[3]))
    shot = grab(box)
    rule = shot[r[1] - box[1]:r[3] - box[1], max(0, r[0] - box[0]):r[2] - box[0]]
    text = shot[t[1] - box[1]:t[3] - box[1], max(0, t[0] - box[0]):t[2] - box[0]]
    return 2 if has_rule(rule) else int(has_text(text, k))


def star_rail(grab, w, h, k, fight=None):
    places = [p[1:] for p in STAR_RAIL if fight is None or p[0] in (None, fight)]
    boxes = {r: (max(0, x0), max(0, y0), min(w, x1), min(h, y1))
             for p in places for r in p if r for x0, y0, x1, y1 in (r.region(w, h, k),)}
    left, top = (min(b[i] for b in boxes.values()) for i in (0, 1))
    shot = grab((left, top, max(b[2] for b in boxes.values()), max(b[3] for b in boxes.values())))
    there = {r: has_text(shot[y0 - top:y1 - top, x0 - left:x1 - left], k, r) for r, (x0, y0, x1, y1) in boxes.items()}
    return max(sum(there[r] for r in p if r) for p in places)


CHECKS = {"genshin": genshin, "starrail": star_rail}


# ---------- which screen of the game is it? ----------
class Page:
    """A page of the game's menus: its title at the top left, or its button, tells it from the others."""

    def __init__(self, title, headed, here=True, silent=False):
        self.title, self.headed = title, headed          # headed: it has a golden sign there, like the page of a team
        self.here, self.silent = here, silent            # it has come to a stop; nobody ever says anything there

    def same(self, other):
        return _alike(self.title, other.title) >= 0.7


def _alike(a, b):
    a, b = a - a.mean(), b - b.mean()
    return float((a * b).sum() / np.sqrt(max(1e-6, float((a * a).sum()) * float((b * b).sum()))))


@lru_cache(None)
def _way_out():
    """The two signs in the top right corner of Star Rail's pages, "close" and "back", white on black, 24 pixels wide:
    as large as in a picture 540 pixels high."""
    from PIL import Image, ImageDraw

    out, u, c = [], 8, 192
    for close in (True, False):
        im = Image.new("L", (384, 384), 0)
        d = ImageDraw.Draw(im)

        def at(*xy):
            return [c + v * u for v in xy]

        if close:
            for x in (-1, 1):
                for y in (-1, 1):
                    d.line(at(5 * x, 5 * y, 18 * x, 18 * y), fill=255, width=round(3.4 * u))
            d.ellipse(at(-2.4, -2.4, 2.4, 2.4), fill=255)
        else:
            wide = round(3.2 * u)
            d.line(at(-13, -13.4, 1, -13.4), fill=255, width=wide)
            d.line(at(-11, 13, 1, 13), fill=255, width=wide)
            d.arc(at(-13.2, -15, 15.6, 14.6), -90, 90, fill=255, width=wide)
            d.polygon(at(-19, -11.8, -8, -20, -8, -11.8), fill=255)
            d.ellipse(at(-18.6, 10.6, -13.8, 15.4), fill=255)
        out.append(np.asarray(im.resize((24, 24), Image.BOX), dtype=np.float32))
    return out


@lru_cache(None)
def _signs():
    flat = [(s - s.mean()).ravel() for s in _way_out()]
    return np.stack([s / np.linalg.norm(s) for s in flat], axis=1)


def star_rail_page(grab, w, h, k):
    """The page of the menus that is open, or None: in the world, in a battle, in a conversation. The sign that closes a
    page comes down from the edge of the screen together with the page, so it is looked for all along its way."""
    from PIL import Image

    corner = Image.fromarray(np.asarray(grab((w - round(86 * k), 0, w - round(26 * k), round(96 * k)))))
    corner = np.asarray(corner.convert("L").resize((30, 48), Image.BOX), dtype=np.float32)
    spots = np.lib.stride_tricks.sliding_window_view(corner, (24, 24)).reshape(-1, 576)
    spots = spots - spots.mean(axis=1, keepdims=True)
    like = spots @ _signs() / np.maximum(np.linalg.norm(spots, axis=1), 96)[:, None]       # (96: hardly anything there)
    best = int(like.argmax())
    if like.flat[best] < 0.55:
        return None
    (y, x), back = divmod(best // 2, 7), best % 2
    if x > 3 and y < 16 and not back:            # the menu behind Esc has it higher and further to the right
        return Page(None, False, silent=True)
    title = np.asarray(grab((round(44 * k), round(40 * k), round(364 * k), round(100 * k))), dtype=np.float32)
    sign = title[:round(56 * k), :round(48 * k)]
    r, g, b = sign[..., 0], sign[..., 1], sign[..., 2]
    gold = ((r > 150) & (r - b > 45) & (g > b) & (r > g)).mean()
    rows, columns = (np.linspace(0, s, c + 1).astype(int)[:-1] for s, c in zip(title.shape, (15, 80)))
    small = np.add.reduceat(np.add.reduceat(title.mean(axis=2), rows, axis=0), columns, axis=1)
    return Page(small, gold > 0.12, here=y > 19)


def is_bright(grab, w, h, k, above=False):
    """Whether it is bright all along where ours go on a page: in the margin at its bottom, or above the team. Looks
    above and below ours."""
    side, thick = round(210 * k), max(1, round(4 * k))
    where = (round(112 * k), round(158 * k)) if above else (h - round(65 * k), h - thick)
    rows = [np.array(grab((side, y, w - side, y + thick)))[:, ::4] for y in where]
    return float(np.percentile(np.concatenate(rows), 10)) > 140


def is_fight(grab, w, h, k):
    """Whether somebody has just been struck in Star Rail's world and a battle begins: there is a flash in the middle of
    the picture, or it goes black."""
    x, y = round(480 * k), round(270 * k)
    a = np.asarray(grab((w // 2 - x, h // 2 - y, w // 2 + x, h // 2 + y)))[::8, ::8]
    return bool((a.min(axis=2) > 235).mean() > 0.2 or (a.max(axis=2) < 16).mean() > 0.5)


class Icons:
    """The white icons in the top right corner while the game is being played, whatever they are: what is white there
    and stays where it is. When a menu or a conversation opens, the game takes them away first: up to half a second
    before the page is there."""

    LIGHT, LESS = 170, 25

    def __init__(self):
        self.seen, self.icons, self.gone_since = [], None, 0.0
        self.last, self.cut = None, False           # cut: they went with all that was behind them


    @staticmethod
    def region(w, h, k):
        """Where they are; the sign that closes a page is there, too."""
        return w - round(640 * k), 0, w, round(100 * k)

    def gone(self, shot, k, now, pointer):
        """Have they just been taken away? pointer: whether the mouse's pointer can be seen. (It can in the menus, and
        those may stay open for long.)"""
        r, g, b = (shot[round(20 * k):round(76 * k), :, c] for c in range(3))
        light = np.minimum(np.minimum(r, g), b)
        before, self.last = self.last, light
        if self.icons is not None:
            there, least = self.icons
            if there.shape == light.shape and (light[there] < least).mean() > 0.4:
                if not self.gone_since:
                    self.gone_since = now
                    beside = ~there.any(axis=0)              # (they may slide away upwards)
                    self.cut = (before is not None and bool(beside.any())
                                and (np.abs(light[:, beside].astype(np.int16) - before[:, beside]) > 6).mean() > 0.6)
                if now - self.gone_since > (20 if pointer else 1):       # another part of the game, with other icons
                    self.__init__()
                return self.icons is not None
        self.gone_since = 0.0
        if not self.seen or now - self.seen[-1][0] >= 0.25:
            self.seen = [x for x in self.seen[-2:] if x[1].shape == light.shape] + [(now, light)]
            least = np.min([x for _, x in self.seen], axis=0)
            there = least >= self.LIGHT
            enough = len(self.seen) == 3 and there.sum() >= 120 * k * k
            self.icons = (there, least[there].astype(np.int16) - self.LESS) if enough else None
        return False


PAPER, INK = np.array([236, 229, 216]), np.array([59, 66, 85])


def genshin_page(grab, w, h, k):
    """The same in Genshin: the button that closes a page or goes back is a disc of light paper with a dark sign on it,
    always in the same two colours: in the top right corner, in Paimon's menu in the top left one. The sign tells a page
    from the one that opened it."""
    y, r = 47.75 * k, 15 * k
    for x in (w - 77.25 * k, 47.75 * k):
        a = np.asarray(grab((round(x - r), round(y - r), round(x + r), round(y + r)))).astype(np.int16)[..., :3]
        paper, ink = (np.abs(a - colour).max(axis=2) < off for colour, off in ((PAPER, 16), (INK, 28)))
        if paper.mean() > 0.2 and 0.12 < ink.mean() < 0.6 and (paper | ink).mean() > 0.55:
            return Page(a.mean(axis=2, dtype=np.float32), True)
    return None


PAGES = {"starrail": star_rail_page, "genshin": genshin_page}
