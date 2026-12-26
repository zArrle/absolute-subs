"""hoyovoice: reads the game's voice files and finds them in its live sound (see csrc/)."""
import ctypes
import os
import sys
import threading

import numpy as np

SR = 8000          # everything here is mono at this rate
TAPS = 144         # samples of 48 kHz sound the low-pass needs on either side

_P, _I, _F = ctypes.c_void_p, ctypes.c_int, ctypes.c_float


class _Hit(ctypes.Structure):
    _fields_ = [("line", _I), ("lag", _I), ("r", _F)]


def _load():
    name = "hoyovoice4.dll" if sys.platform == "win32" else "hoyovoice4.so"     # (another number whenever it changes)
    lib = ctypes.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), "native", name))
    lib.hv_down.argtypes = [_P, _I, _P]
    lib.hv_voice.argtypes = [ctypes.c_char_p, _I, _P, _I, ctypes.POINTER(_I)]
    lib.hv_learn.argtypes = [_P, _I, ctypes.c_char_p, _I]
    lib.hv_compare.argtypes, lib.hv_compare.restype = [_P, _P, _I, _I, ctypes.POINTER(_I)], _F
    lib.hv_id.argtypes, lib.hv_id.restype = [ctypes.c_char_p], ctypes.c_uint64
    lib.hv_distance.argtypes = [_P, _I, _I, _I, _P]
    lib.vm_flat.argtypes, lib.vm_flat.restype = [_P, _I, _P, _I], None
    lib.vm_bank.argtypes, lib.vm_bank.restype = [_I, _I, _I, _I, _P], _P
    lib.vm_free.argtypes, lib.vm_free.restype = [_P], None
    lib.vm_add.argtypes = [_P, _P, _I, _I]
    lib.vm_search.argtypes = [_P, _P, _P, _I, _F, _P, _I]
    lib.vm_search_all.argtypes = [_P, _I, _P, _F, _P, _I, _P]
    lib.vm_made.argtypes, lib.vm_made.restype = [_P] * 5, None
    lib.hv_fast.argtypes = [_I]
    lib.hv_init()
    return lib


LIB = _load()
EIGHT = bool(LIB.hv_fast(-1))            # whether this processor compares eight numbers at a time, or only four


def file_id(name):
    """The number under which a file is kept in the game's packages."""
    return LIB.hv_id(name.encode("utf-8"))


def distance(mask, most):
    """How far every True pixel is from the nearest False one, up to `most` pixels (250 of them, if need be): where it is
    further, some number above that."""
    m = np.ascontiguousarray(mask, dtype=np.uint8)
    out = np.empty(m.shape, dtype=np.float32)
    if LIB.hv_distance(m.ctypes.data, m.shape[1], m.shape[0], most, out.ctypes.data):
        raise MemoryError("no memory for the letters")
    return out


def flat(x, whole=False):
    """Evened out in time and frequency; whole: a clean line, whose pauses stay quiet."""
    x = np.ascontiguousarray(x, dtype=np.float32)
    out = np.empty(len(x), dtype=np.float32)
    LIB.vm_flat(x.ctypes.data, len(x), out.ctypes.data, int(whole))
    return out


def voice(data, seconds=None):
    """A voice file's bytes -> (samples at 8 kHz, whole length in samples)."""
    total = _I()
    cap = int(seconds * SR) if seconds else 8 * SR
    while True:
        out = np.empty(cap, dtype=np.float32)
        n = LIB.hv_voice(data, len(data), out.ctypes.data, cap, ctypes.byref(total))
        if n < 0:
            raise ValueError(f"not a voice file this program can read ({n})")
        if seconds or total.value <= cap:
            return out[:n], total.value
        cap = total.value + 8


def agree(x, h, at, slack=0):
    """How well x agrees with h[at:at+len(x)] (-1..1), h moved by up to slack samples: (r, shift)."""
    n = len(x)
    if at - slack < 0 or at + n + slack > len(h):
        return 0.0, 0
    shift = _I()
    r = LIB.hv_compare(x.ctypes.data, h.ctypes.data + 4 * at, n, slack, ctypes.byref(shift))
    return float(r), shift.value


class Down:
    """48 kHz (or whatever the device has) -> 8 kHz, without a seam between the pieces."""

    def __init__(self, rate=48000):
        self.rate = rate
        self._reset()

    def _reset(self):
        self._in = np.zeros(2 * TAPS, dtype=np.float32)
        self._pos, self._last = 0.0, 0.0     # for other rates: place of the next sample, last sample seen

    def _to48(self, x):
        if self.rate == 48000 or not len(x):
            return x
        step = self.rate / 48000.0
        y = np.concatenate([[self._last], x])
        n = int((len(x) - self._pos) / step)
        at = self._pos + step * np.arange(max(0, n))
        self._pos = self._pos + step * max(0, n) - len(x)
        self._last = float(x[-1])
        return np.interp(at, np.arange(len(y)), y)

    def __call__(self, x):
        self._in = np.concatenate([self._in, np.asarray(self._to48(x), dtype=np.float32)])
        n = len(self._in) - 2 * TAPS
        k = n // 6
        if k <= 0:
            return np.zeros(0, dtype=np.float32)
        out = np.empty(k + 2, dtype=np.float32)
        got = LIB.hv_down(self._in.ctypes.data, 2 * TAPS + (k - 1) * 6 + 1, out.ctypes.data)
        self._in = self._in[k * 6:].copy()
        return out[:got]


class Bank:
    """The beginnings of many lines, ready to be compared with lx samples of live sound. A line is found
    if it began up to n - lx samples before them."""

    def __init__(self, n, lx, size, half=False, made=None):
        """half: only sound up to 2 kHz is compared, twice as fast. made: what made() has given of a bank of this size."""
        self.n, self.lx, self.size, self.half = n, lx, max(1, size), half
        self._made = None if made is None else np.frombuffer(made, dtype=np.uint8)       # (kept as long as the bank)
        self._b = LIB.vm_bank(n, lx, self.size, int(half), None if made is None else self._made.ctypes.data)
        if not self._b:
            raise MemoryError("no memory for the voice lines")

    def __del__(self):
        if getattr(self, "_b", None):
            LIB.vm_free(self._b)
            self._b = None

    def put(self, at, flat_line):
        h = np.ascontiguousarray(flat_line, dtype=np.float32)
        LIB.vm_add(self._b, h.ctypes.data, len(h), at)

    def learn(self, at, data):
        """Straight from a voice file; returns the whole line's length in samples."""
        n = LIB.hv_learn(self._b, at, data, len(data))
        if n < 0:
            raise ValueError(n)
        return n

    def made(self):
        """All that it knows of its lines, as pieces to be written one after the other."""
        (inv, f), (inv_size, f_size) = (_P(), _P()), (ctypes.c_size_t(), ctypes.c_size_t())
        LIB.vm_made(self._b, *map(ctypes.byref, (inv, inv_size, f, f_size)))
        return [(ctypes.c_char * size.value).from_address(at.value) for at, size in ((inv, inv_size), (f, f_size))]

    def search(self, x, least):
        """[(place, samples before x the line began, r)]"""
        return Bank.search_all([self], x, least)[0]

    @staticmethod
    def search_all(banks, x, least):
        """The same in several banks of one kind, for each of them: x is made ready for it only once."""
        x, n = np.ascontiguousarray(x, dtype=np.float32), len(banks)
        assert all(len(x) == b.lx for b in banks)
        hits, found = Bank._room.__dict__.setdefault("hits", (_Hit * 4096)()), (_I * n)()
        LIB.vm_search_all((_P * n)(*[b._b for b in banks]), n, x.ctypes.data, least, hits, len(hits), found)
        out, at = [], 0
        for k in found:
            out.append([(h.line, h.lag, h.r) for h in hits[at:at + k]])
            at += k
        return out

    _room = threading.local()                    # where each thread's hits are written
