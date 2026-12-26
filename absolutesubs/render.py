"""Draws subtitles the way Genshin Impact draws its own overworld dialogue (Star Rail's look: starrail.py).

All numbers were measured on 1920x1080 screenshots of the game's own subtitles and
fitted against them pixel by pixel. The game draws text with TextMeshPro, where the
letter face, the dark outline and the soft shadow under it are all functions of the
distance to the letter's edge. We do the same: the letters are rasterised 3-4x larger,
turned into a signed distance map, and face / outline / shadow are computed from it
with the fitted parameters. Everything scales with the game's picture.
"""
import math
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .fonts import of_size
from .native import distance

TEXT_SIZE = 26.6        # px at 1080p
NAME_SIZE = 29.2
LINE_STEP = 34.0        # baseline to baseline
SHADE = 0.55            # how dark the strip behind the words is, for those who want one
HAZE, HAZE_EDGE = 0.35, 7   # ...and the breath of shadow behind the words where a game is full of flashes; how soft
RULE_TO_NAME = 13.5     # rule centre -> name baseline (above)
RULE_TO_TEXT = 34.5     # rule centre -> first text baseline (below)
MAX_TEXT_W = 960.0      # the game wraps lines at this width
ORN_PAD = 17.5          # text edge -> centre of the small end diamond
TEXT_RGB = (246, 242, 238)
RULE_RGB = (255, 192, 0)
RULE_ALPHA = 0.45
ORN_ALPHA = 0.62
NAME_TOP = (246, 188, 2)    # the name has a faint top-to-bottom gradient
NAME_BOTTOM = (237, 180, 4)
BASELINE_NUDGE = -0.25  # the game's letters sit a quarter pixel higher than whole-pixel baselines
# The game lays letters out by their plain advance widths (no pair kerning) plus a fixed
# extra gap after every letter (not after spaces): measured 0.70 px for text, 1.13 px for names.
TEXT_TRACKING = 0.0263  # in em
NAME_TRACKING = 0.0388

# Edge styles measured on the game's own subtitles. For every letter edge in the screenshots
# the pixels were sampled across the edge, re-centred on the game's own edge and, using both
# bright and dark backgrounds, split into overlay colour and opacity at each distance.
# These parameters reproduce those curves (distances in px at 1080p, measured from the game's edge;
# 'shift' is where the game's edge lies relative to the font outline):
#   face:    softness aa, grown by e
#   outline: opacity a1, reaches r1 px out, softness w1, colour c1
#   shadow:  opacity a2, reaches r2 px out, softness w2, offset (dx, dy), colour c2
TEXT_STYLE = dict(shift=0.00, e=0.113, aa=2.065, a1=0.584, r1=1.779, w1=1.809, c1=(45, 47, 51),
                  a2=0.237, r2=0.957, w2=1.958, dx=-0.244, dy=2.464, c2=(27, 31, 34))
NAME_STYLE = dict(shift=0.00, e=0.231, aa=1.920, a1=0.639, r1=1.656, w1=2.323, c1=(71, 40, 0),
                  a2=0.129, r2=0.835, w2=1.060, dx=-0.256, dy=2.902, c2=(9, 0, 0))


def _px(v):
    return int(math.floor(v + 0.5))


def _shift(a, dy, dx):
    """The picture moved down by dy and to the right by dx pixels."""
    for axis, by in ((0, dy), (1, dx)):
        n, at = a.shape[axis], np.arange(a.shape[axis]) - by
        lo = np.floor(at).astype(int)
        part = (at - lo).astype(a.dtype).reshape((-1, 1) if axis == 0 else (1, -1))
        a = (np.take(a, np.clip(lo, 0, n - 1), axis) * (1 - part)
             + np.take(a, np.clip(lo + 1, 0, n - 1), axis) * part)
    return a


_ABBR = ("Mr.", "Mrs.", "Ms.", "Dr.", "St.", "Jr.", "Sr.", "vs.", "etc.")
_SENTENCE = re.compile(r"[.!?…]+[\"”»』」)']*\s+|[。！？]+[」』”）\"]*\s*")
_CLAUSE = re.compile(r"(?:[,;:]|\s[—–])\s|[、，；：]|——")


def _sentences(text):
    """Sentences with the spaces after them, closing quotes kept with theirs ("...healthy." And now...)."""
    out, start = [], 0
    for m in _SENTENCE.finditer(text):
        if text[:m.end()].rstrip().rsplit(" ", 1)[-1] in _ABBR:
            continue
        out.append(text[start:m.end()])
        start = m.end()
    return [x for x in out + [text[start:]] if x.strip()]


# Chinese, Japanese and Thai don't put spaces between words: a row may end after almost any letter
_DENSE = re.compile(r"[\u0e00-\u0e7f\u3000-\u30ff\u3400-\u9fff\uff00-\uff60]")
_NOT_FIRST = set("、。，．！？：；）」』】》〉”’…—～ーぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ々・％‥)!?,.:;")
_NOT_LAST = set("（「『【《〈“‘([")


def _units(row):
    """Pieces of a row between which it may be broken, with the spaces after them."""
    out = []
    for word in re.findall(r"\S+\s*|\s+", row):
        if not _DENSE.search(word):
            out.append(word)
            continue
        cur = ""
        for ch in word:
            joined = (not cur or ch in _NOT_FIRST or cur[-1] in _NOT_LAST or ch.isspace()
                      or not (_DENSE.match(ch) or _DENSE.match(cur[-1]))
                      or "\u0e31" <= ch <= "\u0e3a" and ch != "\u0e32" or "\u0e45" <= ch <= "\u0e4e"   # Thai marks...
                      or "\u0e40" <= cur[-1] <= "\u0e44")                    # ...and vowels written first
            if joined:
                cur += ch
            else:
                out.append(cur)
                cur = ch
        out.append(cur)
    return out


class Renderer:
    SIZE = {"text": TEXT_SIZE, "name": NAME_SIZE}
    STYLE = {"name": NAME_STYLE, "text": TEXT_STYLE}
    MAX_W, NUDGE = MAX_TEXT_W, BASELINE_NUDGE

    def __init__(self, cfg, font_path, width, height, scale, anchor):
        """width x height: the picture to draw on; scale: 1.0 for a game 1080 pixels high; anchor: the
        middle of the text's baselines."""
        self.cfg = cfg
        self.W, self.H, self.anchor = width, height, anchor
        self.game_k, self.k = scale, scale * float(cfg.get("text_scale", 1.0))
        self.cx = width / 2.0
        self.font_path = font_path
        self.size = {kind: self._pixels(size * self.k) for kind, size in self.SIZE.items()}
        self.fonts = {kind: self._load(font_path, size) for kind, size in self.size.items()}
        self.max_w = min(self.MAX_W * self.k, width - 80 * scale)
        self.ss = 4 if self.k <= 1.1 else (3 if self.k <= 1.6 else 2)  # supersampling
        self._big = {}
        self._adv_cache = {}

    @staticmethod
    def _pixels(size):
        return size

    @staticmethod
    def _load(path, size):
        try:
            return of_size(path, size) if path else ImageFont.load_default(size)
        except Exception:
            return ImageFont.load_default(size)

    def _big_font(self, kind):
        if kind not in self._big:
            self._big[kind] = self._load(self.font_path, self.size[kind] * self.ss)
        return self._big[kind]

    # ---------- layout ----------
    def _plain_advance(self, ch, size):
        """The one that the font gives to this character. (Asked for small letters, Pillow rounds it to whole pixels.)"""
        if "em" not in self._big:
            self._big["em"] = self._load(self.font_path, 1000)
        return self._big["em"].getlength(ch) * size / 1000

    def _advance(self, ch, kind):
        """How far the pen moves after a character, the way the game lays them out."""
        extra = (NAME_TRACKING if kind == "name" else TEXT_TRACKING) * self.size[kind]
        return self._plain_advance(ch, self.size[kind]) + (0.0 if ch == " " else extra)

    def _advances(self, text, kind):
        cache = self._adv_cache.setdefault(kind, {})
        for ch in text:
            if ch not in cache:
                cache[ch] = self._advance(ch, kind)
        return [cache[ch] for ch in text]

    def _pen(self, width):
        """Where a centred row of this width begins."""
        return self.cx - width / 2.0

    def width(self, text, kind="text"):
        return sum(self._advances(text, kind))

    def _pieces(self, row):
        """The units of a row; one that is wider than a row by itself may be broken anywhere."""
        for u in _units(row):
            yield from u if self.width(u.rstrip()) > self.max_w else (u,)

    def wrap(self, text):
        lines = []
        for para in text.split("\n"):
            cur = ""
            for u in self._pieces(para):
                if cur and self.width((cur + u).rstrip()) > self.max_w:
                    lines.append(cur.rstrip())
                    cur = u.lstrip()
                else:
                    cur += u
            lines.append(cur.rstrip())
        return [l for l in lines if l.strip()] or [""]

    # ---------- long lines in portions, like the game's own subtitles ----------
    def portions(self, item):
        """What is shown of an item's text, one after the other."""
        return self.chunks(item["text"])

    def rows(self, item, text=None):
        """The rows of an item's text, or of one of its portions."""
        return self.wrap(item["text"] if text is None else text)

    def chunks(self, text, max_rows=2):
        """Split a long line into portions of at most max_rows rows, at sentence ends where possible,
        else at commas, colons and dashes, else between words. Two characters speaking in turn: at whose
        turn it is."""
        if len(self.wrap(text)) <= max_rows:
            return [text]
        pieces = [p for turn in text.splitlines(keepends=True) for sent in _sentences(turn)
                  for p in self._split_long(sent, max_rows)]
        out, cur = [], ""
        for p in pieces:
            if cur.strip() and len(self.wrap(cur + p)) > max_rows:
                out.append(cur)
                cur = p
            else:
                cur += p
        return [c.strip() for c in out + [cur] if c.strip()]

    def _split_long(self, s, max_rows):
        if len(self.wrap(s)) <= max_rows:
            return [s]
        cuts = [m.end() for m in _CLAUSE.finditer(s)]
        good = [c for c in cuts if s[c:].strip() and len(self.wrap(s[:c].strip())) <= max_rows]
        if good:
            # the clause break nearest the middle among those whose first part fits
            c = min(good, key=lambda c: abs(c - len(s) / 2))
        else:
            c = 0
            for u in self._pieces(s):
                if c and len(self.wrap(s[:c] + u)) > max_rows:
                    break
                c += len(u)
        head, tail = s[:c], s[c:]
        if not head.strip() or not tail.strip():
            return [s]
        return [head] + self._split_long(tail, max_rows)

    def layout(self, items):
        """Text runs and rules for the items (newest at the game's spot, older above)."""
        k, cfg = self.k, self.cfg
        runs, rules = [], []   # runs: (kind, text, baseline); kind = name / text
        bottom_mean = self.anchor
        for item in reversed(items):
            lines = self.rows(item)
            n = max(len(lines), item.get("rows", 1))   # (the name keeps its place through all portions)
            name = item.get("speaker") if cfg["show_speaker"] else ""
            rule_y = bottom_mean - (RULE_TO_TEXT + LINE_STEP * (n - 1) / 2.0) * k
            for i, ln in enumerate(lines):
                runs.append(("text", ln, _px(rule_y + (RULE_TO_TEXT + i * LINE_STEP) * k)))
            if name:
                widest = max(self.width(l) for l in lines)
                box_w = self.max_w if n > 1 else widest
                box_w = max(box_w, self.width(name, "name"))
                rules.append((rule_y, box_w / 2 + ORN_PAD * k))
                nb = _px(rule_y - RULE_TO_NAME * k)
                runs.append(("name", name, nb))
                top = nb - NAME_SIZE * k
            else:
                top = rule_y + (RULE_TO_TEXT - TEXT_SIZE) * k
            bottom_mean = top - 14 * k - (LINE_STEP * (n - 1) / 2.0) * k - RULE_TO_TEXT * k
            if top < 0:
                break
        return runs, rules

    # ---------- drawing ----------
    # (each of these gives [(a picture, where its left and its top edge are)], only as large as need be)
    def _rule(self, y, half_w):
        """Thin gold line with a hollow diamond and a small solid diamond at each end.
        Drawn 4x larger and scaled down, so the small ornaments are smooth like in the game."""
        k, S = self.k, 4
        t_px = max(1, _px(2.0 * k))
        y = math.floor(y - t_px / 2 + 0.5) + t_px / 2   # line covers whole pixel rows
        strip_h = int(16 * k) + 4
        top = int(y - strip_h / 2)
        left, right = max(0, int(self.cx - half_w - 3 * k) - 1), min(self.W, int(self.cx + half_w + 3 * k) + 2)
        big = Image.new("RGBA", ((right - left) * S, strip_h * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(big)
        yy = (y - top) * S
        line_rgba = RULE_RGB + (int(255 * RULE_ALPHA),)
        orn_rgba = RULE_RGB + (int(255 * ORN_ALPHA),)
        t = t_px * S
        dot_l, dot_r = (self.cx - half_w) * S - left * S, (self.cx + half_w) * S - left * S
        d.rectangle([dot_l + 11 * k * S, yy - t / 2, dot_r - 11 * k * S, yy + t / 2 - 1], fill=line_rgba)
        for dx, side in ((dot_l, 1), (dot_r, -1)):
            r = 2.2 * k * S
            d.polygon([(dx, yy - r), (dx + r, yy), (dx, yy + r), (dx - r, yy)], fill=orn_rgba)
            hx = dx + side * 7.4 * k * S
            hw, hh = 3.6 * k * S, 4.7 * k * S
            d.polygon([(hx, yy - hh), (hx + hw, yy), (hx, yy + hh), (hx - hw, yy)],
                      outline=orn_rgba, width=max(1, round(1.6 * k * S)))
        return [(big.resize((right - left, strip_h), Image.BOX), left, max(0, top))]

    def _shade(self, runs):
        """A dark strip behind the words, fading out at its ends and edges (only if it is wished for)."""
        k, half = self.k, max(self.width(text, kind) for kind, text, _ in runs) / 2
        top = min(base - 0.95 * self.size[kind] for kind, _, base in runs) - 8 * k
        bottom = max(base + 0.30 * self.size[kind] for kind, _, base in runs) + 8 * k
        left, right = max(0, int(self.cx - half - 110 * k)), min(self.W, int(self.cx + half + 110 * k) + 1)
        above, below = max(0, int(top - 7 * k)), min(self.H, int(bottom + 7 * k) + 1)
        x, y = np.arange(left, right) + 0.5, np.arange(above, below) + 0.5
        across = np.clip((half + 110 * k - np.abs(x - self.cx)) / (90 * k), 0, 1)
        down = np.clip((np.minimum(y - top, bottom - y) + 7 * k) / (14 * k), 0, 1)
        across, down = (v * v * (3 - 2 * v) for v in (across, down))
        strip = np.zeros((len(y), len(x), 4), np.uint8)
        strip[..., 3] = np.round(255 * SHADE * down[:, None] * across[None, :])
        return [(Image.fromarray(strip), left, above)]

    HAZED = ()              # the kinds of words that have a breath of shadow behind them

    def _haze(self, runs):
        """Barely to be seen, and only where the letters are: they stay readable in front of a flash."""
        if not runs:
            return []
        k, edge = self.k, HAZE_EDGE * self.k
        half = max(self.width(text, kind) for kind, text, _ in runs) / 2 + 3 * edge
        x0, x1 = max(0, int(self.cx - half)), min(self.W, int(self.cx + half) + 1)
        y0 = max(0, int(min(base - self.size[kind] for kind, _, base in runs) - 3 * edge))
        y1 = min(self.H, int(max(base + 0.3 * self.size[kind] for kind, _, base in runs) + 3 * edge) + 1)
        shape = Image.new("L", (x1 - x0, y1 - y0), 0)
        d = ImageDraw.Draw(shape)
        for kind, text, base in runs:
            size, w = self.size[kind], self.width(text, kind) / 2
            d.rectangle([self.cx - w - x0, base - 0.80 * size - y0, self.cx + w - x0, base + 0.24 * size - y0], fill=255)
        soft = np.asarray(shape.filter(ImageFilter.GaussianBlur(edge)), dtype=np.float32)
        haze = np.zeros((y1 - y0, x1 - x0, 4), np.uint8)
        haze[..., 3] = np.round(soft * HAZE)
        return [(Image.fromarray(haze), x0, y0)]

    def _sdf(self, runs, box, st):
        """Signed distance (px at this resolution; <0 inside letters) for the given runs, right wherever it matters for
        this style: that is a few pixels around the edges of the letters."""
        ss = self.ss
        x0, y0, x1, y1 = box
        W, H = (x1 - x0) * ss, (y1 - y0) * ss
        im = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(im)
        for kind, text, base in runs:
            f = self._big_font(kind)
            adv = self._advances(text, kind)
            x = self._pen(sum(adv))
            y = (base + self.NUDGE * self.k - y0) * ss
            for ch, a in zip(text, adv):
                if ch != " ":
                    d.text(((x - x0) * ss, y), ch, font=f, fill=255, anchor="ls")
                x += a
        inside = np.asarray(im) > 127
        if not inside.any():
            return None
        # (three more: a pixel is the mean of ss x ss smaller ones, and the shadow lies between four pixels)
        reach = max(abs(st[at]) + st[width] / 2 for at, width in (("e", "aa"), ("r1", "w1"), ("r2", "w2"))) + abs(st["shift"])
        most = math.ceil((reach * self.k + 3) * ss)
        sd = (distance(~inside, most) - distance(inside, most)) / ss
        return sd.reshape(H // ss, ss, W // ss, ss).mean(axis=(1, 3))

    def _layers(self, sd, st):
        """Alpha maps of shadow, outline and face for a style (distances scaled to 1080p)."""
        k = self.k
        u = sd / k - st["shift"]
        face = np.clip((st["e"] - u) / st["aa"] + 0.5, 0, 1)
        ring = st["a1"] * np.clip((st["r1"] - u) / st["w1"] + 0.5, 0, 1)
        us = _shift(u, st["dy"] * k, st["dx"] * k)
        shadow = st["a2"] * np.clip((st["r2"] - us) / st["w2"] + 0.5, 0, 1)
        return shadow, ring, face

    def _fill(self, kind, rows, top, bottom):
        """The colour of the letters in each row of pixels."""
        if kind == "text":
            return np.broadcast_to(np.array(TEXT_RGB) / 255.0, (len(rows), 1, 3))
        t = np.clip((rows - top) / max(1.0, bottom - top), 0, 1)[:, None, None]
        return (np.array(NAME_TOP) + (np.array(NAME_BOTTOM) - np.array(NAME_TOP)) * t) / 255.0

    def render(self, items):
        """items: oldest first (normally just one). Returns an RGBA image W x H."""
        whole = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        if items:
            whole.paste(*self.draw(items))
        return whole

    def draw(self, items):
        """The same, but only the part of it that has something on it: (this image, where it belongs)"""
        W, H, k = self.W, self.H, self.k
        runs, rules = self.layout(items)
        behind = self._shade(runs) if self.cfg.get("background") else self._haze([r for r in runs if r[0] in self.HAZED])
        for rule in rules:
            behind += self._rule(*rule)

        m = int(8 * k) + 2
        # all work happens inside the box that holds the text (rules included)
        half = max(self.width(t, kd) for kd, t, _ in runs) / 2 + m + 4 * k
        for _, half_w, *_ in rules:
            half = max(half, half_w + 12 * k)
        ux0, ux1 = max(0, int(self.cx - half)), min(W, int(self.cx + half) + 1)
        uy0 = max(0, int(min(b for _, _, b in runs) - 40 * k))
        uy1 = min(H, int(max(b for _, _, b in runs) + 16 * k))
        for rule_y, *_ in rules:
            uy0 = max(0, min(uy0, int(rule_y - 12 * k)))
        left, top = (min([u] + [part[n] for part in behind]) for n, u in ((1, ux0), (2, uy0)))
        right = min(W, max([ux1] + [x + part.width for part, x, _ in behind]))
        bottom = min(H, max([uy1] + [y + part.height for part, _, y in behind]))
        out = Image.new("RGBA", (right - left, bottom - top), (0, 0, 0, 0))
        for part, x, y in behind:
            out.alpha_composite(part, (x - left, y - top))
        sub = np.asarray(out.crop((ux0 - left, uy0 - top, ux1 - left, uy1 - top)), dtype=np.float32) / 255.0
        acc_a = sub[..., 3].copy()
        acc_c = sub[..., :3] * acc_a[..., None]
        for kind, style in self.STYLE.items():
            sel = [r for r in runs if r[0] == kind]
            if sel:
                f = self.fonts[kind]
                xs0, ys0, xs1, ys1 = [], [], [], []
                for _, text, base in sel:
                    w = self.width(text, kind)
                    bb = f.getbbox(text, anchor="ls")
                    xs0.append(self.cx - w / 2 - 4 * k); xs1.append(self.cx + w / 2 + 4 * k)
                    ys0.append(base + bb[1]); ys1.append(base + bb[3])
                box = (max(0, int(min(xs0)) - m), max(0, int(min(ys0)) - m),
                       min(W, int(max(xs1)) + m + 1), min(H, int(max(ys1)) + m + 1))
                if box[2] <= box[0] or box[3] <= box[1]:
                    continue
                sd = self._sdf(sel, box, style)
                if sd is None:
                    continue
                shadow, ring, face = self._layers(sd, style)
                fill = np.broadcast_to(self._fill(kind, np.arange(box[1], box[3], dtype=np.float32), min(ys0), max(ys1)),
                                       face.shape + (3,))
                bx0, by0, bx1, by1 = max(box[0], ux0), max(box[1], uy0), min(box[2], ux1), min(box[3], uy1)
                if bx1 <= bx0 or by1 <= by0:
                    continue
                cut = (slice(by0 - box[1], by1 - box[1]), slice(bx0 - box[0], bx1 - box[0]))
                shadow, ring, face, fill = shadow[cut], ring[cut], face[cut], fill[cut]
                sl = (slice(by0 - uy0, by1 - uy0), slice(bx0 - ux0, bx1 - ux0))
                c, a = acc_c[sl], acc_a[sl]
                for alpha, colour in ((shadow, np.array(style["c2"]) / 255.0),
                                      (ring, np.array(style["c1"]) / 255.0),
                                      (face, fill)):
                    al = alpha[..., None]
                    c = colour * al + c * (1 - al)
                    a = alpha + a * (1 - alpha)
                acc_c[sl], acc_a[sl] = c, a
        rgb = np.where(acc_a[..., None] > 1e-4, acc_c / np.maximum(acc_a[..., None], 1e-4), 0)
        rgba = np.dstack([np.clip(rgb * 255 + 0.5, 0, 255), np.clip(acc_a * 255 + 0.5, 0, 255)]).astype(np.uint8)
        out.paste(Image.fromarray(rgba), (ux0 - left, uy0 - top))
        return out, (left, top)
