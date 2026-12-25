"""Star Rail's battles at double speed have recordings of their own: the same words said faster, or only the last of
them. No list of the game names these. Ours does (tools/starrail_short.json), but a character newer than our list isn't
in it yet. Until then such a recording gets the text of the line of the game that it sounds most like: it is the same
voice saying the same words, so the two are laid on each other, faster here and slower there (dynamic time warping).

Tried on all characters of version 4.8 as if they were new: two of three short lines are found this way, and nineteen
of twenty texts are the right ones."""
import numpy as np

from .native import SR, flat

PIECE, STEP, BANDS, KEPT = 256, 128, 20, 12   # 32 ms of sound every 16 ms, in so many bands
BLOCK, VOICED = 160, 0.3                      # 20 ms of an evened-out sound are voice above this mean square
LEAST = 0.5                                   # seconds of voice: in shorter ones somebody only gasps
FARTHEST, COPY = 0.5, 0.13                    # the largest distance believed; below that it is the same recording


def _filters():
    f, mel = np.arange(PIECE // 2 + 1) * SR / PIECE, np.linspace(170, 2100, BANDS + 2)       # 120 to 3800 Hz
    lo, mid, hi = (700 * (10 ** (mel[k:k + BANDS, None] / 2595) - 1) for k in range(3))
    return np.clip(np.minimum((f - lo) / (mid - lo), (hi - f) / (hi - mid)), 0, None).T


FILTERS, WINDOW = _filters(), np.hanning(PIECE)


def features(sound):
    """What the voice is like in every step of 16 ms: the shape of its spectrum and how that changes, without pauses."""
    if len(sound) < 2 * PIECE:
        return np.zeros((0, 2 * KEPT))
    x = np.lib.stride_tricks.sliding_window_view(sound, PIECE)[::STEP] * WINDOW
    power = np.abs(np.fft.rfft(x)) ** 2
    loud = power.sum(axis=1)
    bands = np.log(power[loud > loud.max() * 1e-4] @ FILTERS + 1e-7)
    if len(bands) < 3:
        return np.zeros((0, 2 * KEPT))
    shape = np.fft.irfft(np.concatenate([bands, bands[:, ::-1]], axis=1))[:, 1:KEPT + 1]
    shape = shape - shape.mean(axis=0)
    v = np.concatenate([shape, 2 * np.gradient(shape, axis=0)], axis=1)
    return v / np.sqrt((v ** 2).sum(axis=1, keepdims=True) + 1e-6)


def distance(short, line):
    """How far the short one is from the most alike part of the line: 0 the same, 1 nothing in common."""
    if min(len(short), len(line)) < 4:
        return 9.0
    d = 1 - short @ line.T
    far = np.full((2, d.shape[1]), 9e9)
    before, last = far[0], d[0]
    for i in range(1, len(d)):
        way = far[1].copy()
        way[1:] = np.minimum(last[:-1], before[:-1] + d[i - 1, 1:])        # one step each; two of the short one's
        way[2:] = np.minimum(way[2:], last[:-2])                          # two of the line's
        before, last = last, way + d[i]
    return float(last.min()) / len(d)


def assign(lines, sounds):
    """lines: {line: its sound}, all of a character; sounds: [(sound, the lines it may belong to)]
    -> the line of each, or None: only a gasp, a copy of a line, or nothing like them"""
    lines, out = {i: features(a) for i, a in lines.items()}, []
    for sound, which in sounds:
        evened, v, best = flat(sound, True), features(sound), (9.0, None)
        k = len(evened) // BLOCK
        if ((evened[:k * BLOCK].reshape(k, BLOCK) ** 2).mean(axis=1) > VOICED).sum() * BLOCK >= LEAST * SR and not any(
                abs(len(v) - len(w)) < 0.1 * len(v) and distance(v, w) < COPY for w in lines.values()):
            best = min(((distance(v, lines[i]), i) for i in which if i in lines), default=best)
        out.append(best[1] if best[0] <= FARTHEST else None)
    return out
