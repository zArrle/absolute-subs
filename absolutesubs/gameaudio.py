"""The sound of one program only (WASAPI process loopback, Windows 10 2004 and later).

Videos, music and calls never reach the subtitles this way: Windows hands over just what the
game itself plays. Plain ctypes, nothing to install.
"""
import ctypes
import sys
import threading
import time
import uuid
from ctypes import POINTER, byref, c_int32, c_int64, c_uint8, c_uint16, c_uint32, c_uint64, c_void_p

import numpy as np

RATE, CHANNELS = 48000, 2
DEVICE = "VAD\\Process_Loopback"
SILENT = 0x2                                     # AUDCLNT_BUFFERFLAGS_SILENT
LOOPBACK, EVENTCALLBACK = 0x00020000, 0x00040000  # AUDCLNT_STREAMFLAGS_*
E_NOINTERFACE = ctypes.c_int32(0x80004002).value
E_POINTER = ctypes.c_int32(0x80004003).value

# COM uses the Windows calling convention; elsewhere (tests) the ordinary one
FUNC = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)


def _iid(text):
    return (c_uint8 * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


IID_IUnknown = _iid("00000000-0000-0000-c000-000000000046")
IID_IAgileObject = _iid("94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90")
IID_CompletionHandler = _iid("41d949ab-9862-444a-80f6-c261334da5eb")
IID_IAudioClient = _iid("1cb9ad4c-dbfa-4c32-b178-c2f568a703b2")
IID_IAudioCaptureClient = _iid("c8adbd64-e71e-48a0-a4de-185c395cd317")

# places of the methods in their tables (0-2 are QueryInterface, AddRef, Release)
RELEASE = 2
OP_GET_RESULT = 3
CLIENT_INITIALIZE, CLIENT_START, CLIENT_STOP, CLIENT_SET_EVENT, CLIENT_GET_SERVICE = 3, 10, 11, 13, 14
CAPTURE_GET_BUFFER, CAPTURE_RELEASE_BUFFER, CAPTURE_NEXT_PACKET = 3, 4, 5


class WaveFormat(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("tag", c_uint16), ("channels", c_uint16), ("rate", c_uint32), ("bytes_per_sec", c_uint32),
                ("block", c_uint16), ("bits", c_uint16), ("extra", c_uint16)]


class ActivationParams(ctypes.Structure):
    """AUDIOCLIENT_ACTIVATION_PARAMS for a process loopback."""
    _fields_ = [("kind", c_int32), ("pid", c_uint32), ("mode", c_int32)]


class PropVariant(ctypes.Structure):
    """PROPVARIANT holding a blob."""
    _fields_ = [("vt", c_uint16), ("r1", c_uint16), ("r2", c_uint16), ("r3", c_uint16),
                ("size", c_uint32), ("data", c_void_p)]


class AudioError(OSError):
    def __init__(self, what, code):
        super().__init__(f"{what}: 0x{code & 0xFFFFFFFF:08X}")
        self.code = code & 0xFFFFFFFF


def _check(what, hr):
    if hr < 0:
        raise AudioError(what, hr)


def _call(obj, index, *args):
    """Call a COM method: args are (type, value) pairs."""
    table = ctypes.cast(obj, POINTER(POINTER(c_void_p)))[0]
    fn = FUNC(c_int32, c_void_p, *[t for t, _ in args])(table[index])
    return fn(obj, *[v for _, v in args])


class _Done:
    """The object Windows calls back when the stream is ready."""

    def __init__(self):
        self.event = threading.Event()
        known = {bytes(IID_IUnknown), bytes(IID_IAgileObject), bytes(IID_CompletionHandler)}

        def query(this, iid, out):
            if not out:
                return E_POINTER
            if ctypes.string_at(iid, 16) in known:
                out[0] = this
                return 0
            out[0] = None
            return E_NOINTERFACE

        def completed(this, op):
            self.event.set()
            return 0

        self._keep = (FUNC(c_int32, c_void_p, c_void_p, POINTER(c_void_p))(query),
                      FUNC(c_uint32, c_void_p)(lambda this: 2),
                      FUNC(c_uint32, c_void_p)(lambda this: 1),
                      FUNC(c_int32, c_void_p, c_void_p)(completed))
        self._table = (c_void_p * 4)(*[ctypes.cast(f, c_void_p).value for f in self._keep])
        self._object = (c_void_p * 1)(ctypes.addressof(self._table))
        self.ptr = ctypes.addressof(self._object)


class _Windows:
    """The few Windows functions this needs (replaced in tests)."""

    def __init__(self):
        k, o = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ole32")
        self.activate = ctypes.WinDLL("mmdevapi").ActivateAudioInterfaceAsync
        self.co_init, self.co_uninit = o.CoInitializeEx, o.CoUninitialize
        self.create_event, self.close = k.CreateEventW, k.CloseHandle
        self.wait = k.WaitForSingleObject
        self.declare()

    def declare(self):
        self.activate.argtypes = [ctypes.c_wchar_p, c_void_p, c_void_p, c_void_p, POINTER(c_void_p)]
        self.activate.restype = c_int32
        self.co_init.argtypes, self.co_init.restype = [c_void_p, c_uint32], c_int32
        self.co_uninit.argtypes, self.co_uninit.restype = [], None
        self.create_event.argtypes = [c_void_p, c_int32, c_int32, c_void_p]
        self.create_event.restype = c_void_p
        self.close.argtypes, self.close.restype = [c_void_p], c_int32
        self.wait.argtypes, self.wait.restype = [c_void_p, c_uint32], c_uint32


class Flow:
    """Windows sends nothing at all while a program is silent. This tells how much silence that was: without it the
    sound that follows would come too early, and a line that pauses for breath would be lost."""

    def __init__(self, rate):
        self.rate, self.count, self.begun = rate, 0, None

    def missing(self, frames, now):
        """So many frames have just come (or none): how many frames of silence belong before them."""
        self.count += frames
        begun = now - self.count / self.rate         # had it never been silent, it would have begun then
        if self.begun is None or begun < self.begun:
            self.begun = begun
        late = begun - self.begun
        if late < 0.03:
            self.begun += 0.002 * late               # the two clocks don't run at quite the same speed
            return 0
        n = int(late * self.rate)
        self.count += n
        return n


# Windows may still hold on to a callback object after we are done with it
_kept = []


class GameCapture:
    """Everything one program (and what it started) plays, as 48 kHz stereo turned to mono."""
    rate = RATE

    def __init__(self, pid, push, win=None):
        self.pid, self.push, self.win = pid, push, win
        self.error = None            # why it stopped, if it wasn't asked to
        self.running = False         # Windows is delivering
        self.heard = False           # at least one sample that isn't pure silence
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="game sound")

    def start(self):
        self.thread.start()

    def stop(self):
        self._stop.set()
        if self.thread.is_alive():
            self.thread.join(timeout=2)
        self.running = False

    # ---------- the capture thread ----------
    def _run(self):
        try:
            self.win = self.win or _Windows()
            self.win.co_init(None, 0)            # COINIT_MULTITHREADED
            try:
                self._capture()
            finally:
                self.win.co_uninit()
        except Exception as e:
            self.error = e
        self.running = False

    def _activate(self):
        """Ask Windows for an IAudioClient that hears only our program."""
        params = ActivationParams(1, self.pid, 0)   # process loopback, the program and its children
        blob = PropVariant(vt=65, size=ctypes.sizeof(params), data=ctypes.addressof(params))   # VT_BLOB
        done = _Done()
        _kept.append((done, params, blob))
        op = c_void_p()
        _check("ActivateAudioInterfaceAsync", self.win.activate(
            DEVICE, ctypes.addressof(IID_IAudioClient), ctypes.addressof(blob), done.ptr, byref(op)))
        try:
            if not done.event.wait(5):
                raise AudioError("no answer from Windows", 0x80070102)
            result, client = c_int32(), c_void_p()
            _check("GetActivateResult", _call(op, OP_GET_RESULT, (POINTER(c_int32), byref(result)),
                                              (POINTER(c_void_p), byref(client))))
            _check("the game's sound isn't available", result.value)
            return client
        finally:
            _call(op, RELEASE)

    def _capture(self):
        client = self._activate()
        capture, ready = c_void_p(), None
        try:
            fmt = WaveFormat(1, CHANNELS, RATE, RATE * CHANNELS * 2, CHANNELS * 2, 16, 0)
            _check("Initialize", _call(client, CLIENT_INITIALIZE, (c_int32, 0),
                                       (c_uint32, LOOPBACK | EVENTCALLBACK), (c_int64, 2_000_000), (c_int64, 0),
                                       (c_void_p, ctypes.addressof(fmt)), (c_void_p, None)))
            _check("GetService", _call(client, CLIENT_GET_SERVICE,
                                       (c_void_p, ctypes.addressof(IID_IAudioCaptureClient)),
                                       (POINTER(c_void_p), byref(capture))))
            ready = self.win.create_event(None, 0, 0, None)
            _check("SetEventHandle", _call(client, CLIENT_SET_EVENT, (c_void_p, ready)))
            _check("Start", _call(client, CLIENT_START))
            self.running, flow = True, Flow(RATE)
            while not self._stop.is_set():
                self.win.wait(ready, 40)
                parts = self._drain(capture)
                n = flow.missing(sum(len(p) for p in parts), time.perf_counter())
                if n:
                    self.push(np.zeros(n, dtype=np.float32))
                for p in parts:
                    self.push(p)
            _call(client, CLIENT_STOP)
        finally:
            if capture:
                _call(capture, RELEASE)
            _call(client, RELEASE)
            if ready:
                self.win.close(ready)

    def _drain(self, capture):
        """The sound that has come since the last time."""
        n, parts = c_uint32(), []
        while True:
            _check("GetNextPacketSize", _call(capture, CAPTURE_NEXT_PACKET, (POINTER(c_uint32), byref(n))))
            if not n.value:
                return parts
            data, frames, flags = c_void_p(), c_uint32(), c_uint32()
            _check("GetBuffer", _call(capture, CAPTURE_GET_BUFFER, (POINTER(c_void_p), byref(data)),
                                      (POINTER(c_uint32), byref(frames)), (POINTER(c_uint32), byref(flags)),
                                      (POINTER(c_uint64), None), (POINTER(c_uint64), None)))
            if frames.value:
                if flags.value & SILENT or not data.value:
                    pcm = np.zeros(frames.value, dtype=np.float32)
                else:
                    raw = np.frombuffer(ctypes.string_at(data, frames.value * CHANNELS * 2), dtype=np.int16)
                    pcm = raw.reshape(-1, CHANNELS).astype(np.float32).mean(axis=1) / 32768.0
                    self.heard = self.heard or bool(raw.any())
                parts.append(pcm)
            _check("ReleaseBuffer", _call(capture, CAPTURE_RELEASE_BUFFER, (c_uint32, frames.value)))


def find_process(names):
    """The id of a running program with one of these names (None if there is none)."""
    return next(iter(find_processes(names).values()), None)


def find_processes(names):
    """{name in small letters: the id of a running program with it}, for those of these names that are running.
    An exited game can hang around with its last thread stuck in a driver: that one is skipped."""
    if sys.platform != "win32":
        return {}
    from ctypes import wintypes as wt

    class Entry(ctypes.Structure):
        _fields_ = [("size", wt.DWORD), ("usage", wt.DWORD), ("pid", wt.DWORD), ("heap", ctypes.c_size_t),
                    ("module", wt.DWORD), ("threads", wt.DWORD), ("parent", wt.DWORD), ("priority", wt.LONG),
                    ("flags", wt.DWORD), ("exe", wt.WCHAR * 260)]

    k = ctypes.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.argtypes, k.CreateToolhelp32Snapshot.restype = [wt.DWORD, wt.DWORD], wt.HANDLE
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(Entry)]
    k.CloseHandle.argtypes = [wt.HANDLE]
    names = {n.lower() for n in names}
    snap = k.CreateToolhelp32Snapshot(2, 0)      # TH32CS_SNAPPROCESS
    found = {}
    try:
        e = Entry()
        e.size = ctypes.sizeof(Entry)
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            if e.exe.lower() in names and e.threads > 1:
                found[e.exe.lower()] = e.pid
            ok = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return found
