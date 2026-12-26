"""Which program is listened to, and when."""
import ctypes
import types
import unittest
from ctypes import POINTER, c_int32, c_uint32, c_void_p
from unittest import mock

import fake_game  # noqa: F401  (finds the program)
import numpy as np

from absolutesubs import audio
from absolutesubs.gameaudio import FUNC, SILENT, Flow, GameCapture


class Capture:
    """In place of gameaudio.GameCapture"""
    all, works = [], True

    def __init__(self, pid, push):
        self.pid, self.push, self.on, self.rate = pid, push, False, 48000
        self.running = self.heard = self.works
        self.error = None if self.works else OSError("no")
        Capture.all.append(self)

    def start(self):
        self.on = True

    def stop(self):
        self.on = False


class Silence(unittest.TestCase):
    """Windows sends 10 ms of sound at a time, and nothing at all while the game is silent."""

    def play(self, silent, late=()):
        """The frames that come out, silence included, for ten seconds of game."""
        flow, out, waiting, t = Flow(48000), 0, 0, 0.0
        for n in range(1000):
            t = n / 100 + 0.004
            if not any(a <= n < b for a, b in silent):
                waiting += 480
            if any(a <= n < b for a, b in late) or (not waiting and n % 4):
                continue                              # nobody has looked yet
            out += waiting + flow.missing(waiting, t)
            waiting = 0
        return out / 48000

    def test_as_long_as_it_was(self):
        for silent in ((), ((300, 420),), ((100, 104), (300, 420), (430, 431), (700, 999))):
            self.assertAlmostEqual(self.play(silent), 10.0, delta=0.05, msg=silent)

    def test_sound_that_is_only_late_is_not_made_longer(self):
        self.assertAlmostEqual(self.play((), late=((200, 215), (500, 530))), 10.0, delta=0.011)


class Packets(unittest.TestCase):
    """What Windows hands over, 10 ms of both ears at a time, becomes one sound from -1 to 1."""

    def test_every_packet(self):
        rng = np.random.default_rng(5)
        wanted = [rng.integers(-32768, 32768, (480, 2), dtype=np.int16), np.zeros((480, 2), np.int16),
                  np.full((441, 2), 32767, np.int16), np.full((480, 2), -32768, np.int16),
                  rng.integers(-3, 4, (160, 2), dtype=np.int16)]
        waiting, given = list(wanted), []

        def next_packet(this, n):
            n[0] = len(waiting[0]) if waiting else 0
            return 0

        def get_buffer(this, data, frames, flags, a, b):
            data[0], frames[0], flags[0] = waiting[0].ctypes.data, len(waiting[0]), SILENT if len(waiting[0]) == 441 else 0
            return 0

        def release_buffer(this, n):
            given.append((n, len(waiting.pop(0))))
            return 0

        number, pointer = POINTER(c_uint32), POINTER(c_void_p)
        ways = (FUNC(c_int32, c_void_p, pointer, number, number, c_void_p, c_void_p)(get_buffer),
                FUNC(c_int32, c_void_p, c_uint32)(release_buffer), FUNC(c_int32, c_void_p, number)(next_packet))
        table = (c_void_p * 6)(None, None, None, *(ctypes.cast(f, c_void_p).value for f in ways))
        first = c_void_p(ctypes.addressof(table))
        capture = c_void_p(ctypes.addressof(first))
        c = GameCapture(1, None)
        parts = c._drain(*c._ways(capture))
        wanted[2][:] = 0                                             # Windows says that this one is silent
        self.assertEqual([p.dtype for p in parts], [np.float32] * 5)
        for part, both in zip(parts, wanted, strict=True):
            self.assertTrue((part == both.astype(np.float64).mean(axis=1) / 32768).all())
        self.assertEqual(given, [(len(x), len(x)) for x in wanted])
        self.assertTrue(c.heard)
        self.assertEqual(c._drain(*c._ways(capture)), [])


class Listening(unittest.TestCase):
    def setUp(self):
        self.now, Capture.all = [100.0], []
        p = mock.patch.object(audio, "time", types.SimpleNamespace(monotonic=lambda: self.now[0]))
        p.start()
        self.addCleanup(p.stop)
        self.state = {}
        self.everything = mock.MagicMock(side_effect=AssertionError("listens to everything"))
        self.s = audio.SoundSource({}, self.state, Capture, self.everything, lambda names: None)
        with mock.patch("builtins.print"):
            self.s.start()

    def on(self, seconds=1.0):
        self.now[0] += seconds
        self.s.read_raw()
        return [c.pid for c in Capture.all if c.on]

    def test_one_game_after_another(self):
        self.assertEqual(self.on(), [])
        self.state["game_pid"] = 7
        self.assertEqual(self.on(), [7])
        self.state["game_pid"] = 8
        self.assertEqual(self.on(), [8])

    def test_a_game_that_is_being_closed_is_let_go(self):
        self.state["game_pid"] = 7
        self.assertEqual(self.on(), [7])
        self.state["closing"] = True
        self.assertEqual(self.on(0.05), [])
        self.assertEqual(self.on(5), [])
        self.state["closing"] = False                 # it was only another window of its own
        self.assertEqual(self.on(), [7])

    def test_when_windows_cannot_separate_it(self):
        self.everything.side_effect = None
        self.state["game_pid"] = 7
        with mock.patch.object(Capture, "works", False), mock.patch("builtins.print"):
            for _ in range(6):
                self.on(1.5)
        self.assertTrue(self.everything.called)
        self.assertEqual(len(Capture.all), 2)         # tried twice


if __name__ == "__main__":
    unittest.main()
