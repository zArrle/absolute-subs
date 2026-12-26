"""Finds the character's line in the game's sound, says it at once, and follows it to its end.

The game plays the very same file every time a character says a line, so nothing has to be guessed:
the newest fraction of a second is compared with the beginnings of the lines (native.Bank), first of
the characters heard lately (the party), and a few times a second of everybody. A line found is then
followed: its file tells exactly what must be heard now. When that stops being heard, the line was cut
off (another skill, another character, a menu).
"""
import collections
import json
import os
import queue
import re
import sys
import threading
import time
import traceback

import numpy as np

from . import __version__, learned
from .native import EIGHT, SR, Bank, agree, flat, voice

HOP = 160                    # look at the sound every 20 ms
QUICK = (2048, 1000)         # 0.12 s of sound against the first quarter of a second of a line
FAST = (4096, 1600)          # 0.2 s of sound against the first 0.5 s of a line
SLOW = (8192, 4000)          # 0.5 s of sound against its first second: for lines drowned in noise
BEGIN = SLOW[0]              # samples of a line's beginning kept
PAD = 8
BLOCK, VOICED = 160, 0.3     # 20 ms of an evened-out line with a mean square above this are voice
EARLY = 480                  # a line is taken from this many samples before its first voice, if silence comes first
KEEP = 4 * SR                # live sound kept
PARTY, FOES = 6, 3           # characters, and enemies, whose lines are looked for all the time
# Looks at everybody's lines: so many seconds between them, 22 times as long as a look takes (16 times on processors that
# compare only four numbers at once), but not more than this: every other look is a long one, and a line's beginning can
# be seen by it for half a second
SCAN_EVERY, SCAN_SHARE, SCAN_LATEST = 0.08, 22 if EIGHT else 16, 0.22
RESUME = 90.0                # a menu pauses the voice; for this long the line may still go on
STILL = 0.12                 # a line being followed is still heard; chance rarely gives more at a known place
FAINT = 0.17                 # where no more than this can be expected, not hearing it says nothing (a word fading away)
AHEAD = 4.0                  # seconds of the rest of a paused line looked for
ASTRAY = 1100                # samples a line may jump while it is said: a game that is silent sends no sound at all

# How the party's lines are looked for: (sound and line, the least agreement worth a closer look, every so many times).
# The first ones know the beginnings of what is said out in the world and in battle, the last one everything else
LOOKS = (QUICK, 0.36, 1), (FAST, 0.23, 2), (SLOW, 0.17, 8), (SLOW, 0.17, 24)
LEARNERS = 6                 # so many threads learn the lines, if the processor has twice as many
BEGINNINGS = 500             # of the lines that were compared last, 16 KB each
TIRED = 0.3                  # a look takes this much of the time until the next one: every other time is enough then

BETWEEN = re.compile(r"[\W_]+")      # what stands between words

AGAIN, LATE_START = 6000, 36000   # a long line can also be joined late: every 0.75 s of its first 4.5 s,
LATE = 6000                       # going by this much of the newest sound
# A technique that begins a battle is drowned by the entrance for its first half second, and whoever says it may not
# have spoken yet, so that only the looks at everybody know the line: they are too rare for the quarter of a second
# in which it could be found (Aha's "Trust me. We'll win." was missed). These lines of everybody have a small bank of
# their own with pieces from further inside, looked at so often (in turns of _look); few lines, so less agreement
# is worth a closer look, and joining one late needs less doubt left out than for any line at any place.
LOUD_EVERY, LOUD_LEAST, LOUD_STEP, LOUD_PIECES = 6, 0.14, 4000, 4
LATE_DOUBT, LOUD_DOUBT = 0.10, 0.04


def sure(seconds):
    """The agreement needed to believe in a line of which this much voice has been heard. Measured on
    game sound, chance alone gives at most 0.27 for 0.12 s, 0.20 for 0.2 s and 0.15 for 0.4 s."""
    return 0.12 + 0.038 / max(seconds, 0.05)


def soon(seconds):
    """The same for the first quarter of a second of what somebody in the party says. Of their few hundred lines, chance
    alone gives at most 0.41 for 0.06 s, 0.30 for 0.1 s and 0.25 for 0.15 s."""
    return min(sure(seconds), 0.17 + 0.024 / max(seconds, 0.05))


def gently():
    """This thread comes after those of the game, which is starting: let it have the processor."""
    if sys.platform == "win32":
        import ctypes

        k = ctypes.windll.kernel32
        k.GetCurrentThread.restype = ctypes.c_void_p
        k.SetThreadPriority(ctypes.c_void_p(k.GetCurrentThread()), -1)


def voiced(h):
    """Seconds of voice in an evened-out piece of a line."""
    k = len(h) // BLOCK
    return float(((h[:k * BLOCK].reshape(k, BLOCK) ** 2).mean(axis=1) > VOICED).sum()) * BLOCK / SR if k else 0.0


class Following:
    """A line that is being said."""

    def __init__(self, line, start, r, whole, length, p0=0.0):
        self.line, self.start = line, start          # start: sample of the live sound where its file begins
        self.whole, self.length = whole, length      # evened out; samples until the voice in it ends
        self.level = max(0.15, r)                    # how clearly it is heard (running average)
        self.power = 1.0                             # ...and how loud the line itself was then
        self.gone = 0.0                              # seconds it hasn't been heard for
        self.heard_to = start                        # sample up to which it was surely heard
        self.p0, self.on_screen, self.was_shown = p0, False, False
        self.waited = False                          # something else had to be read first


class Paused:
    """A line cut off in the middle, and the pieces it may go on with (a menu only pauses the voice)."""

    def __init__(self, f, now):
        self.line, self.length, self.when = f.line, f.length, now
        first = max(0, f.heard_to - f.start - int(0.35 * SR))
        size, step = SLOW[0], SLOW[0] - 2 * FAST[1]
        self.places = list(range(first, min(f.length - FAST[1] // 2, first + int(AHEAD * SR)), step))
        self.bank, self.pieces = Bank(size, FAST[1], len(self.places)), []
        for k, a in enumerate(self.places):
            piece = np.zeros(size, dtype=np.float32)
            got = f.whole[PAD + a:PAD + min(f.length, a + size)]
            piece[:len(got)] = got
            self.pieces.append(piece)
            self.bank.put(k, piece)


class Finder:
    def __init__(self, voices, emit, cfg, state=None, party_file=None, background=True, keep=None):
        """keep: a file for what has been learned of the lines, so that it is learned once after a game update"""
        self.voices, self.emit, self.cfg = voices, emit, cfg
        self.state = state if state is not None else {}
        self.party_file, self.keep = party_file, keep
        self.raw = np.zeros(KEEP, dtype=np.float32)
        self.n = 0                                   # samples heard so far (= end of self.raw)
        self.heard_at = time.monotonic()             # when the newest of them was heard
        self._looked, self._turn, self._effort = 0, 0, 0.0        # (effort: seconds a look for the party takes)
        self._lock = threading.Lock()
        self._begin, self._whole = collections.OrderedDict(), collections.OrderedDict()
        self._lead = np.full(len(voices.lines), -1, np.int32)     # samples of each line's file before its words begin
        self.following, self.paused = [], []
        self.said = {}                               # line -> start of its latest appearance
        self.finished = {}                           # words said to their end -> when they began
        self.party = []
        self._kits = collections.OrderedDict()       # who -> their lines, ready to be looked for
        self._wanted, self._background = queue.Queue(), background
        self.learned, self._unread = set(), False    # (a line couldn't be read: what was learned isn't kept)
        self._as_of = None                           # (see _now)
        self.everybody = None
        self.loud = None                             # (a bank, [(line, where in it)]): everybody's techniques
        self._found = collections.deque()            # from the thread that looks at everybody
        self.busy_until = 0.0                        # the line on the screen is to be read until then
        self.left = 0                                # how many times the game has been left for another window
        self.shown_at = self.boss_until = 0.0        # since when it is there; a boss says it, and it is still being read
        self._stop, self.ready = threading.Event(), threading.Event()          # (ready: all the lines are known)
        self._load_party()
        if background:
            for job in (self._learn_party, self._learn_everybody):
                threading.Thread(target=job, daemon=True, name="learning the voices").start()

    # ---------- lines ----------
    def _voice(self, i, seconds=None):
        """The sound of a line from where its words begin: some files begin with silence, and while standing idle
        somebody may first do something."""
        file, at = self.voices.read(i), int(self._lead[i])
        a = voice(file, seconds and seconds + max(0, at) / SR)[0]
        if at < 0:
            at = int(self.voices.lines[i]["skip"] * SR)
            loud = np.flatnonzero(self._loud(flat(a[at:at + BEGIN], True)))
            if not len(loud):
                loud = np.flatnonzero(self._loud(flat(voice(file, 3.0)[0][at:], True)))
            if len(loud) and loud[0] * BLOCK > 2 * EARLY:
                at += int(loud[0]) * BLOCK - EARLY
            self._lead[i] = at
            if at and seconds:
                a = voice(file, seconds + at / SR)[0]
        return a[at:]

    @staticmethod
    def _loud(f):
        """Which 20 ms of an evened-out piece are voice."""
        k = len(f) // BLOCK
        return (f[:k * BLOCK].reshape(k, BLOCK) ** 2).mean(axis=1) > VOICED if k else np.zeros(0, bool)

    def begin(self, i):
        """The evened-out beginning of a line, with PAD zeros in front."""
        with self._lock:
            kept = self._begin.get(i)
            if kept:
                self._begin.move_to_end(i)
        if not kept:
            a = self._beginning(i)
            step = max(1e-9, float(np.abs(a).max())) / 32767
            kept = np.round(a / step).astype(np.int16), np.float32(step)
            with self._lock:
                self._begin[i] = kept
                while len(self._begin) > BEGINNINGS:
                    self._begin.popitem(last=False)
        h = np.zeros(PAD + BEGIN + PAD, dtype=np.float32)
        h[PAD:PAD + BEGIN] = kept[0] * kept[1]
        return h

    def _beginning(self, i):
        a, h = flat(self._voice(i, BEGIN / SR), True), np.zeros(BEGIN, dtype=np.float32)
        h[:len(a)] = a
        return h

    def early_part(self, i):
        """The first seconds of a line, evened out."""
        return flat(self._voice(i, LATE_START / SR + 1.2), True)

    def whole(self, i):
        """(the whole line evened out with PAD zeros around, samples until its voice ends)"""
        w = self._whole.get(i)
        if w is None:
            f = flat(self._voice(i), True)
            h = np.zeros(len(f) + 2 * PAD + SLOW[1], dtype=np.float32)
            h[PAD:PAD + len(f)] = f
            loud = np.flatnonzero(self._loud(f))
            w = self._whole[i] = (h, int(loud[-1] + 1) * BLOCK if len(loud) else len(f))
            while len(self._whole) > 24:
                self._whole.popitem(last=False)
        return w

    # ---------- who is in the party ----------
    def _load_party(self):
        try:
            with open(self.party_file, encoding="utf-8") as fh:
                names = json.load(fh)
        except (OSError, ValueError, TypeError):
            names = []
        who = {self._mark(w): w for w in self.voices.of}
        self._kits_file = self.keep and self.party_file and os.path.splitext(self.party_file)[0] + ".bin"
        self._kits_kept = self._kept(self._kits_file, copy=True) or {}
        self._kits_of = {name.rsplit(" ", 1)[0] for name in self._kits_kept}
        self.set_party([who[x] for x in names if isinstance(x, str) and x in who][:PARTY + FOES])

    def _foe(self, who):
        return self.voices.lines[self.voices.of[who][0]]["foe"]

    def _mark(self, who):
        """What a character is kept as in the party file: the name of the sound of their first line."""
        return self.voices.lines[self.voices.of[who][0]]["file"]

    def set_party(self, party):
        self.party = list(party)
        for w in self.party:
            self._prepare(w)

    def _prepare(self, who):
        if who in self._kits:
            return
        if self._background:
            self._wanted.put(who)
        else:
            self._kits[who] = self._kit(who)

    def _learn_party(self):
        while not self._stop.is_set():
            try:
                who = self._wanted.get(timeout=0.5)
                if who not in self._kits:
                    kit = self._kit(who)
                    self._kits[who] = kit
                for old in [w for w in list(self._kits) if w not in self.party][:max(0, len(self._kits) - 2 * PARTY)]:
                    del self._kits[old]
            except queue.Empty:
                pass
            except Exception:
                traceback.print_exc()

    def _save_party(self):
        if self.party_file:
            try:
                os.makedirs(os.path.dirname(self.party_file), exist_ok=True)
                with open(self.party_file, "w", encoding="utf-8") as fh:
                    json.dump([self._mark(w) for w in self.party], fh)
            except OSError:
                pass

    def _save_kits(self):
        """What has been learned of the party for its next game: that it is there from its first moment on."""
        mine = {self._mark(w): self._kits[w] for w in self.party if w in self._kits}
        if mine and set(mine) != self._kits_of:
            self._keep(self._kits_file, {f"{who} {n}": bank for who, kit in mine.items() for n, (bank, _) in enumerate(kit)})

    def _kit(self, who):
        """The lines of one character, ready to be looked for: [(bank, [(line, where in it)])], one for each of LOOKS"""
        ids = [i for i in self.voices.of[who] if self.voices.where[i]]
        field = [i for i in ids if self.voices.lines[i]["field"]]
        starts = [(i, 0) for i in field]
        # from inside a long line, whose beginning was drowned in noise; and what is only listed in the profile
        rest = [(i, a) for i in field if self.voices.lines[i]["long"] for a in range(AGAIN, LATE_START, AGAIN)]
        rest += [(i, 0) for i in ids if not self.voices.lines[i]["field"]]
        kit, late, mark, begins = [], (None, None), self._mark(who), {}
        for n, ((shape, _, _), which) in enumerate(zip(LOOKS, (starts, starts, starts, rest))):
            if f"{mark} {n}" in self._kits_kept:
                kit.append((self._kits_kept.pop(f"{mark} {n}"), which))
                continue
            bank = Bank(*shape, len(which), half=True)
            for k, (i, a) in enumerate(which):
                try:
                    if a and late[0] != i:
                        late = i, self.early_part(i)
                    if not a and i not in begins:
                        begins[i] = self._beginning(i)
                    h = late[1][a:] if a else begins[i]
                    if len(h) > shape[1]:
                        bank.put(k, h[:shape[0]])
                except ValueError:
                    pass
                except OSError:
                    self._unread = True
            kit.append((bank, which))
        return kit

    def _is_here(self, who):
        """This character has just spoken."""
        if self.party[:1] == [who]:
            return
        new = who not in self.party
        both = [who] + [w for w in self.party if w != who]
        foes = [w for w in both if self._foe(w)][:FOES]              # they mustn't push the team out of it
        ours = [w for w in both if not self._foe(w)][:PARTY]
        self.party = [w for w in both if w in foes or w in ours]
        self._prepare(who)
        if new:
            self._save_party()

    # ---------- everybody else ----------
    def _learn_everybody(self):
        """The lines everybody says out in the world, in the background: they tell who joined the party."""
        try:
            t0 = time.monotonic()
            try:
                known = self.learn_everybody()
            finally:
                self.ready.set()
            if self._stop.is_set():
                return
            print(f"All voice lines {'known from last time' if known else 'learned'}: {len(self.learned)} in {time.monotonic() - t0:.1f} s")
            if not known:                            # (the game may be starting from the same disk: nothing waits for it)
                threading.Thread(target=self._keep_everybody, daemon=True, name="keeping what was learned").start()
            seen, turn, wait, took = 0, 0, SCAN_EVERY, 0.0
            while not self._stop.wait(wait):
                n = self.n
                if n == seen or not self.state.get("game_active", True):
                    continue
                seen, turn, t = n, turn + 1, time.perf_counter()
                # on a page of a menu other things are said than elsewhere. (Now and then all of them: who knows)
                self._found.extend(self.look_at_everybody(turn % 2 == 0, self.state.get("page") if turn % 8 > 1 else None))
                t = time.perf_counter() - t
                wait, took = max(SCAN_EVERY, min(SCAN_LATEST, SCAN_SHARE * t)), took + t
                if turn == 200 and self.cfg.get("print_debug"):
                    print(f"   (a look at everybody's lines takes {1000 * took / turn:.1f} ms)")
        except Exception:
            traceback.print_exc()

    def learn_everybody(self, only_read=False):
        """Two banks of the lines that are said out in the world and in battle: the first half second of each, and
        the first second. What is said where a team is put together and at a technique also from further inside: a
        newcomer says it, and it may begin with a pause or be drowned at first. What is said on a page of the menus
        has banks of its own; on the page about a character that is also what they say standing idle. What ordinary
        enemies shout is short, and there is much of it: only the first half second. True if it was known from last time."""
        kept = self._kept(self.keep) or {}
        if only_read and not kept:
            return
        lines, everybody = self.voices.lines, []
        ids = [i for i in self.voices.in_order() if lines[i]["field"]]
        if kept:
            self._lead, self.learned = kept["lead"].copy(), set(kept["learned"].tolist())
        for page in (False, True):
            mine = [i for i in ids if lines[i]["page"] == page or page and lines[i]["idle"]]
            slow = [(i, 0) for i in mine if not lines[i]["minor"]]
            quick, both = slow + [(i, 0) for i in mine if lines[i]["minor"]], len(slow)
            slow += [(i, a) for i in mine if lines[i]["loud"] or lines[i]["team"] for a in (AGAIN, 2 * AGAIN, 3 * AGAIN)]
            if mine and kept:
                everybody.append((page, (kept[f"fast {page}"], quick), (kept[f"slow {page}"], slow)))
            elif mine:
                banks = Bank(*FAST, len(quick), half=True), Bank(*SLOW, max(1, len(slow)), half=True)
                if not self._fill(*banks, quick, slow, both):
                    return
                everybody.append((page, (banks[0], quick), (banks[1], slow)))
        self.everybody = everybody
        if kept:
            self.loud = "loud" in kept and (kept["loud"], [tuple(x) for x in kept["loud lines"].tolist()]) or None
            return True
        self.loud = self._learn_loud([i for i in ids if lines[i]["loud"] and not lines[i]["page"]])

    def _keep_everybody(self):
        try:
            self.keep_everybody()
            self.learn_everybody(only_read=True)     # (from now on in the file: the memory it was learned in is free again)
        except Exception:
            traceback.print_exc()

    def keep_everybody(self):
        """What learn_everybody() has learned, for the next start."""
        parts = {f"{name} {page}": bank for page, *two in self.everybody for name, (bank, _) in zip(("fast", "slow"), two)}
        if self.loud:
            parts.update({"loud": self.loud[0], "loud lines": np.array(self.loud[1])})
        self._keep(self.keep, {"lead": self._lead.copy(), "learned": np.array(sorted(self.learned)), **parts})

    def _now(self):
        """What a file kept by us depends on: how we learn, and what from. Nothing if the game's files can't be looked at."""
        if self._as_of is None:
            how = [__version__, LOOKS, FAST, SLOW, BLOCK, VOICED, EARLY, AGAIN, LATE_START, LOUD_STEP, LOUD_PIECES]
            try:
                self._as_of = how + self.voices.now()
            except OSError:
                self._as_of = []
        return self._as_of

    def _kept(self, path, copy=False):
        return learned.load(path, self._now(), copy) if path and self._now() else None

    def _keep(self, path, parts):
        if path and self._now() and not self._unread:
            learned.save(path, self._now(), parts)

    def _learn_loud(self, ids):
        which, parts = [], []
        for i in ids:
            try:
                part = self.early_part(i)
            except (OSError, ValueError) as e:
                self._unread = self._unread or isinstance(e, OSError)
                continue
            for a in range(0, LOUD_STEP * LOUD_PIECES, LOUD_STEP):
                if len(part) > a + SLOW[1]:
                    which.append((i, a))
                    parts.append(part[a:a + SLOW[0]])
            if self._stop.is_set():
                return None
        if not which:
            return None
        bank = Bank(*SLOW, len(which), half=True)
        for k, h in enumerate(parts):
            bank.put(k, h)
        return bank, which

    def look_at_loud(self):
        """[(line, the sample at which it may have begun)] of everybody's techniques"""
        bank, which = self.loud
        x, n = self._newest(bank.lx)
        if x is None:
            return []
        hits = sorted(bank.search(x, LOUD_LEAST), key=lambda h: -h[2])[:4]
        return [(which[k][0], n - bank.lx - lag - which[k][1]) for k, lag, _ in hits]

    def _fill(self, fast_bank, slow_bank, quick, slow, both):
        """both: so many at the beginning of quick and slow are the same. Several threads share the work: a second or two
        instead of a quarter of a minute, so that somebody who goes from one game to the other needn't wait."""
        empty, todo = np.zeros(SLOW[0], dtype=np.float32), quick + slow[both:]
        for bank, places in ((fast_bank, len(quick)), (slow_bank, len(slow))):
            if places:
                bank.put(places - 1, empty[:bank.n])         # (from now on a bank's size doesn't change)
        parts = iter([range(k, min(k + 48, len(quick))) for k in range(0, len(quick), 48)] +
                     [range(k, min(k + 48, len(todo))) for k in range(len(quick), len(todo), 48)])
        lock = threading.Lock()

        def work():
            gently()
            part, whose = None, None
            while not self._stop.is_set():
                with lock:
                    these = next(parts, None)
                if these is None:
                    break
                for k in these:
                    i, a = todo[k]
                    try:
                        if k >= len(quick):                  # further inside the line
                            if whose != i:
                                part, whose = self.early_part(i), i
                            if len(part) > a + SLOW[1]:
                                slow_bank.put(both + k - len(quick), part[a:a + SLOW[0]])
                            continue
                        h = flat(self._voice(i, BEGIN / SR), True)
                        if len(h) > SLOW[1] and k < both:
                            slow_bank.put(k, h)
                        if len(h) > FAST[1]:
                            fast_bank.put(k, h[:FAST[0]])
                        self.learned.add(i)
                    except ValueError:
                        pass
                    except Exception as e:                   # it can't be read just now, or there is no memory left for it
                        if not self._unread and not isinstance(e, OSError):
                            traceback.print_exc()
                        self._unread = True
            self.voices.close()                              # (each thread has files of its own open)

        helpers = [threading.Thread(target=work, daemon=True) for _ in range(max(1, min(LEARNERS, (os.cpu_count() or 2) // 2)))]
        for t in helpers:
            t.start()
        for t in helpers:
            t.join()
        return not self._stop.is_set()

    def look_at_everybody(self, long_too=True, page=None):
        """[(line, the sample at which it may have begun)]; page: only what is said on a page of the menus (True),
        or only what is said elsewhere (False)"""
        out = []
        for of_page, *banks in self.everybody:
            if page is not None and bool(page) != of_page and len(self.everybody) > 1:
                continue
            for (bank, which), least in zip(banks[:1 + long_too], (0.30, 0.17)):
                x, n = self._newest(bank.lx)
                if x is None:
                    break
                hits = sorted(bank.search(x, least), key=lambda h: -h[2])[:6]
                out += [(which[k][0], n - bank.lx - lag - which[k][1]) for k, lag, _ in hits]
        return out

    # ---------- listening ----------
    def _newest(self, count):
        """(the newest samples evened out, their end), or None if it's silent."""
        with self._lock:
            x, n = self.raw[-(count + 512):].copy(), self.n
        if float(np.abs(x[-count:]).max()) < 2e-4:
            return None, n
        return flat(x)[-count:], n

    def _part(self, a, b):
        """Live sound from sample a to b, evened out."""
        with self._lock:
            n = self.n
            off = n - KEEP
            lo = max(0, a - 512 - off)
            x = self.raw[lo:min(KEEP, b + 256 - off)].copy()
        a, b = a - off - lo, b - off - lo
        x[:max(0, KEEP - n - lo)] = 0
        return flat(x)[a:b]

    def hear(self, sound, at=None):
        """New sound of the game (8 kHz mono)."""
        k = len(sound)
        if k:
            with self._lock:
                if k >= KEEP:
                    self.raw[:] = sound[-KEEP:]
                else:
                    self.raw[:-k] = self.raw[k:].copy()
                    self.raw[-k:] = sound
                self.n += k
        self.heard_at = time.monotonic() if at is None else at
        while self.n - self._looked >= HOP:
            self._looked = self.n if self.n - self._looked < 3 * HOP else self.n   # after a hitch: only the newest
            self._look()

    def time_of(self, sample):
        return self.heard_at - (self.n - sample) / SR

    def _look(self):
        self._follow()
        tried = set()
        while self._found:
            line, start = self._found.popleft()
            self._consider(line, start, tried)
        kits = [self._kits[w] for w in self.party if w in self._kits]
        self._turn, begun, slower = self._turn + 1, time.perf_counter(), 1 + (self._effort > TIRED * HOP / SR)
        for n_look, ((_, lx), least, every) in enumerate(LOOKS):
            if not kits:
                break
            if self._turn % (every if n_look else slower):
                continue
            x, n = self._newest(lx)
            if x is None:
                break
            found = Bank.search_all([k[n_look][0] for k in kits], x, least)
            hits = sorted(((r, i, n - lx - lag - a) for (_, which), some in zip((k[n_look] for k in kits), found)
                           for (i, a), lag, r in ((which[k], lag, r) for k, lag, r in some)), reverse=True)
            for _, line, start in hits[:5]:
                self._consider(line, start, tried, soon if n_look < 2 and n - start <= SR // 4 else sure)
        self._effort += 0.02 * (time.perf_counter() - begun - self._effort)
        if self.loud and self._turn % LOUD_EVERY == 0:
            for line, start in self.look_at_loud():
                self._consider(line, start, tried)
        self._resume()
        self._screen()

    def _consider(self, line, start, tried, enough=sure):
        """A line may have begun at this sample: check everything heard since then."""
        if (line, start // 40) in tried:
            return
        tried.add((line, start // 40))
        for f in self.following:
            if f.line == line and abs(f.start - start) < SR // 4:
                self._align(f, start)
                return
        if any(abs(at - start) < SR // 4 for at in (self.said.get(line, -10 ** 9),
                                                    self.finished.get(self._words(line), -10 ** 9))):
            return                                   # that very one, already dealt with
        r, seconds = self._agreement(line, start)
        if r < enough(seconds):
            return
        # one mouth: somebody whose line can still be heard since then hasn't begun another. (The game has some lines
        # several times: whole, and shorter or in two parts for fast battles)
        mine = next((f for f in self.following if self._mouth(f.line) == self._mouth(line)), None)
        both = mine and (self._within(line, mine.line) or self._within(mine.line, line))
        if mine and abs(start - mine.start) >= SR // 10 and self._since(mine, start) >= 0.8 * r:
            return
        # two lines at the same moment: the better one. (Of a line and a part of it the one that was heard first)
        shown = mine if mine and mine.on_screen and self._within(line, mine.line) else None
        for f in list(self.following):
            if abs(f.start - start) < SR // 10:
                if f.level >= (r - 0.15 if f is mine and both else r):
                    return
                self.following.remove(f)
                if self.voices.lines[f.line]["text"] == self.voices.lines[line]["text"]:
                    shown = f                        # (the game has some lines twice)
        self._begins(line, start, r)
        if shown:                                    # those words are on the screen already
            self.following[-1].on_screen, self.following[-1].was_shown = shown.on_screen, shown.was_shown

    def _align(self, f, start):
        """The line that is being said, but a little earlier or later. A steady voice is much the same from one wave to the
        next, so in the first moment it may have been taken for that: now it shows which of them is right."""
        if abs(f.start - start) < 3 or self.n - max(f.start, start) < SR // 8 or self.n - start > SR:
            return
        r = self._agreement(f.line, start)[0]
        if r > self._since(f, start) + 0.1:
            f.start = self.said[f.line] = start
            f.level, f.gone, f.heard_to = max(f.level, r), 0.0, self.n

    def _mouth(self, line):
        """Who says it: a character, or somebody at their side who has a name of their own."""
        l = self.voices.lines[line]
        return l["who"], "" if l["speaker"] == self.voices.names[l["who"]] else l["speaker"]

    def _words(self, line):
        return self._mouth(line), self.voices.lines[line]["text"]

    def _within(self, line, other):
        """Whether one line's words are all in the other."""
        a, b = (f" {re.sub(BETWEEN, ' ', self.voices.lines[i]['text']).strip().lower()} " for i in (line, other))
        return a in b

    def _agreement(self, line, start):
        """(agreement of what was heard since `start` with the line, seconds of voice compared): all of it,
        or just the newest part if that is clearer (the beginning may have been drowned in noise)."""
        passed = self.n - start
        if passed < SR // 8 or passed > LATE_START + BEGIN:
            return 0.0, 0.0
        best = (0.0, 0.0)
        if passed <= BEGIN:
            h = self.begin(line)
            r, _ = agree(self._part(start, self.n), h, PAD, 3)
            best = r, voiced(h[PAD:PAD + passed])
            if passed <= LATE or r >= sure(best[1]):
                return best
        h = self.begin(line) if passed <= BEGIN else self.whole(line)[0]
        at = PAD + passed - LATE
        r, _ = agree(self._part(self.n - LATE, self.n), h, at, 3)
        t = voiced(h[at:at + LATE])
        doubt = LOUD_DOUBT if self.voices.lines[line]["loud"] else LATE_DOUBT
        return (r - doubt, t) if t >= 0.3 else best  # joined late: only if it is beyond doubt

    def _since(self, f, start):
        """How well a line being followed agrees with what was heard since this sample."""
        a, n = max(start, f.start, self.n - BEGIN), min(self.n, f.start + len(f.whole) - 2 * PAD)
        if n - a < SR // 8:
            return 0.0
        return agree(self._part(a, n), f.whole, PAD + a - f.start, 2)[0]

    def _begins(self, line, start, r, p0=0.0, why=""):
        l = self.voices.lines[line]
        whole, length = self.whole(line)
        self.said[line] = start
        # one mouth: an earlier line of the same character is over
        for f in [f for f in self.following if self._mouth(f.line) == self._mouth(line)]:
            self.following.remove(f)
        f = Following(line, start, r, whole, length, p0)
        f.heard_to = self.n
        self.following.append(f)
        self.paused = [p for p in self.paused if self._mouth(p.line) != self._mouth(line)]
        self._is_here(l["who"])
        f.debug = f"[{why}{(self.n - start) / SR:.2f} s into the line, {r:.2f}]"

    # ---------- following ----------
    def _follow(self):
        for f in list(self.following):
            at = self.n - f.start                    # where in the line we should be now
            if at >= f.length:
                self.following.remove(f)
                self._over(f, "done", f.start + f.length)
                continue
            n = min(1600, at)
            h = f.whole[PAD + at - n:PAD + at]
            if n < 400 or voiced(h) < 0.5 * n / SR:
                continue                             # a pause in the line itself: nothing to go by
            r, shift = agree(self._part(self.n - n, self.n), f.whole, PAD + at - n, 2)
            if r < STILL and at >= LATE:
                r = max(r, self._back_on_track(f, at))
            step, power = HOP / SR, float(np.dot(h, h)) / n
            if r >= STILL:
                f.level += 0.15 * (min(r, 0.9) - f.level)
                f.power += 0.15 * (power - f.power)
                f.gone = max(0.0, f.gone - 2 * step)
                if f.gone == 0.0:
                    f.heard_to = self.n
                    self.state["voice_at"] = self.heard_at
            elif power >= 0.7 * f.power or f.level * (power / f.power) ** 0.5 >= FAINT:
                f.gone += step
                patience = 0.24 if f.level >= 0.45 else 0.32 if f.level >= 0.3 else 0.48
                if f.gone >= patience - 1e-6:
                    self.following.remove(f)
                    left = f.length - (f.heard_to - f.start)
                    if left < 0.25 * SR:
                        self._over(f, "done", f.heard_to)
                    else:
                        self._over(f, "cut", f.heard_to)
                        if left > 0.6 * SR:
                            self.paused = (self.paused + [Paused(f, time.monotonic())])[-3:]

    def _back_on_track(self, f, at):
        """The line isn't where it should be: is it a little further, or a little behind? Puts it right."""
        slack = min(ASTRAY, at - LATE, len(f.whole) - PAD - at)
        t = voiced(f.whole[PAD + at - LATE:PAD + at])
        if slack < 40 or t < 0.25:
            return 0.0
        r, shift = agree(self._part(self.n - LATE, self.n), f.whole, PAD + at - LATE, slack)
        if r < sure(t) + 0.10:                       # (so many places tried: chance gives more)
            return 0.0
        f.start -= shift
        self.said[f.line] = f.start
        return r

    def _over(self, f, status, end):
        if status == "done":
            self.finished[self._words(f.line)] = f.start
        if f.on_screen:
            self.emit([{"status": status, "text": f.on_screen, "voice_end": self.time_of(end)}])
            f.on_screen = False
            if status == "cut":
                self.boss_until = 0.0
            if status == "cut" and self.cfg.get("print_debug"):
                print(f"   (cut off {(f.start + f.length - end) / SR:.1f} s before its end)")

    def _resume(self):
        """A line cut off by a menu goes on from where it stopped."""
        for p in list(self.paused):
            if time.monotonic() - p.when > RESUME:
                self.paused.remove(p)
                continue
            x, n = self._newest(FAST[1])
            if x is None:
                return
            hits = sorted(p.bank.search(x, 0.24), key=lambda h: -h[2])
            for k, lag, r in hits[:1]:
                if r >= sure(voiced(p.pieces[k][lag:lag + FAST[1]])):
                    at = p.places[k] + lag                       # where in the line x begins
                    self.paused.remove(p)
                    self._begins(p.line, n - FAST[1] - at, r, p0=at / max(1, p.length), why="goes on, ")

    # ---------- what is on the screen ----------
    def _screen(self):
        """Which of the lines being said is the one shown."""
        active, left = self.state.get("game_active", True), self.state.get("left", 0)
        if not active or left != self.left:              # nothing is on the screen any more
            self.left, self.busy_until, self.boss_until = left, 0.0, 0.0
            for f in self.following:
                f.on_screen = False
        if not self.following or not active:
            return
        now = time.monotonic()
        f = self._most_wanted(now)
        if f is None:
            return
        l = self.voices.lines[f.line]
        left = (f.start + f.length - self.n) / SR
        if f.on_screen or left < (0.8 if f.p0 or f.was_shown else 0.3 if f.waited else -0.2 if l["minor"] else -1.0):
            return                                   # ("はい" is over before it is recognised: shown all the same)
        if (f.was_shown or l["minor"]) and now < self.busy_until:
            return                                   # another one spoke meanwhile: let that be read first
        nick = self.cfg["nickname"] or self.voices.player
        text = l["text"].replace("{NICKNAME}", nick)
        for g in self.following:
            g.on_screen = False
        f.on_screen, f.was_shown, self.shown_at = text, True, now
        self.boss_until = now + 0.4 + len(text) / 17 if l["foe"] and not l["minor"] else 0.0
        self.busy_until = max(now + 1.5, self.time_of(f.start + f.length) + 1.0)
        at = max(f.p0, (self.n - f.start) / f.length if self.n - f.start > 1.2 * SR else 0.0)
        self.state["voice_at"] = self.heard_at
        self.emit([{"speaker": self.name(f.line), "text": text, "falls": l["falls"], "battle": l["battle"],
                    "team": l["team"], "page": l["page"], "idle": l["idle"], "loud": l["loud"],
                    "debug": getattr(f, "debug", ""), "start_at": self.time_of(f.start), "est": f.length / SR, "p0": at,
                    "done": False}])

    def _most_wanted(self, now):
        """The newest line of a character; what an enemy says waits until the characters are done, and ordinary enemies,
        of whom many may shout at once, wait for everybody else. But where the characters shout the same few words all
        the time (BOSSES_FIRST), what a boss says may be read before the next of them comes."""
        lines, team, bosses, others = self.voices.lines, [], [], []
        for f in self.following:
            l = lines[f.line]
            if not l["minor"] or self.cfg.get("ordinary_enemies", True):
                (others if l["minor"] else bosses if l["foe"] else team).append(f)
        if self.voices.BOSSES_FIRST and not (team and lines[team[-1].line]["falls"]):
            if now < self.boss_until or bosses and not bosses[-1].was_shown and now >= self.shown_at + 0.7:
                for f in team:
                    f.waited = f.waited or not f.was_shown
                return bosses[-1] if bosses else None
        return (team or bosses or others or [None])[-1]

    def name(self, line):
        """Who says it. ("" for two characters who say a line together: the text has their names then.)"""
        l = self.voices.lines[line]
        said_by = l["speaker"].replace("{NICKNAME}", self.cfg["nickname"] or self.voices.player)
        return said_by or (self.cfg["nickname"] or self.voices.player if l["alone"] and l["player"] else "")

    def close(self):
        self._stop.set()
        self._save_party()
        self._save_kits()
