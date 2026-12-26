"""What the program listens to: the game's own sound, or everything the speakers play where Windows
can't give the sound of a single program."""
import threading
import time

import numpy as np

from .programs import GAMES, find_process


class LoopbackCapture:
    def __init__(self, device_hint=""):
        import pyaudiowpatch as pyaudio

        self._pa_mod = pyaudio
        self.pa = pyaudio.PyAudio()
        self.device = self._find_device(device_hint)
        self.rate = int(self.device["defaultSampleRate"])
        self.channels = int(self.device["maxInputChannels"])
        self._raw = []
        self._lock = threading.Lock()
        self.last_audio_time = time.monotonic()
        self.stream = None

    def _find_device(self, hint):
        pa, pyaudio = self.pa, self._pa_mod
        loopbacks = list(pa.get_loopback_device_info_generator())
        if not loopbacks:
            raise RuntimeError("No WASAPI loopback devices found.")
        if hint:
            for d in loopbacks:
                if hint.lower() in d["name"].lower():
                    return d
            print(f"Audio device containing '{hint}' not found, using default speakers.")
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        speakers = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
        for d in loopbacks:
            if speakers["name"] in d["name"]:
                return d
        return loopbacks[0]

    def _callback(self, in_data, frame_count, time_info, status):
        data = np.frombuffer(in_data, dtype=np.int16).astype(np.float32) / 32768.0
        if self.channels > 1:
            data = data.reshape(-1, self.channels).mean(axis=1)
        with self._lock:
            self._raw.append(data)
        self.last_audio_time = time.monotonic()
        return (None, self._pa_mod.paContinue)

    def start(self):
        self.stream = self.pa.open(
            format=self._pa_mod.paInt16,
            channels=self.channels,
            rate=self.rate,
            input=True,
            input_device_index=self.device["index"],
            frames_per_buffer=int(self.rate * 0.05),
            stream_callback=self._callback,
        )
        self.stream.start_stream()

    def read_raw(self):
        """(all audio captured since the last call, its rate)"""
        with self._lock:
            chunks, self._raw = self._raw, []
        return (np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)), self.rate

    def stop(self):
        if self.stream is not None:
            self.stream.stop_stream()
            self.stream.close()
        self.pa.terminate()


class SoundSource:
    """The game's own sound, so a video or music in the background never becomes subtitles.
    Falls back to everything the PC plays if Windows can't separate the game."""

    SILENT_TOO_LONG = 25.0     # the game is in front and has never made a sound: something is off

    def __init__(self, cfg, state, capture=None, everything=None, find=None, games=GAMES):
        from . import gameaudio

        self.cfg, self.state = cfg, state
        self._capture = capture or gameaudio.GameCapture
        self._everything = everything or (lambda: LoopbackCapture(cfg.get("audio_device", "")))
        self._find, self._games = find or find_process, games
        self.only_game = not cfg.get("audio_device")
        self.cap = None            # the current capture
        self.all = None            # LoopbackCapture, when listening to everything
        self._raw, self._lock, self._came = [], threading.Lock(), threading.Event()
        self.last_audio_time = time.monotonic()
        self._next_look = 0.0
        self._front_since = None
        self._retries = 0

    def _push(self, pcm):
        with self._lock:
            self._raw.append(pcm)
        self.last_audio_time = time.monotonic()
        self._came.set()

    def wait(self, seconds):
        """Until there is something new to read, but not longer than this."""
        if self.all is not None:
            time.sleep(min(seconds, 0.012))
        else:
            self._came.wait(seconds)
            self._came.clear()

    def start(self):
        if self.only_game:
            print("Listening to: the game only (videos, music and calls are ignored)")
        else:
            self._listen_to_everything()

    def _listen_to_everything(self, why=None):
        if why:
            print(f"   Can't hear the game separately ({why}): listening to everything the PC plays.")
        self.only_game = False
        self._drop()
        self.all = self._everything()
        self.all.start()
        print(f"Listening to: {self.all.device['name']}")

    def _drop(self):
        if self.cap is not None:
            self.cap.stop()
            self.cap = None
        with self._lock:
            self._raw = []

    def _follow(self, now):
        """Keep listening to the game that is being played (it may be restarted, or be another game)."""
        if self.state.get("closing"):      # let go of it at once: nothing of ours may keep it from closing
            if self.cap is not None:
                self._drop()
            return
        if self.cap is not None and self.cap.error is not None:
            err, worked = self.cap.error, self.cap.running or self.cap.heard
            self._drop()
            self._retries += 1
            if not worked and self._retries >= 2:
                self._listen_to_everything(err)
                return
            self._next_look = now + 1.0
        if now < self._next_look:
            return
        self._next_look = now + 0.5
        pid = self.state.get("game_pid")
        if not pid and self.cap is None:
            pid = self._find(self._games)
        if pid and (self.cap is None or self.cap.pid != pid):
            self._drop()
            self._front_since = None
            self.cap = self._capture(pid, self._push)
            self.cap.start()
        if self.cap is not None:
            if self.cap.heard:
                self._retries, self._front_since = 0, None
            elif not (self.cap.running and self.state.get("game_pid") and self.state.get("game_active")):
                self._front_since = None
            elif self._front_since is None:
                self._front_since = now
            elif now - self._front_since > self.SILENT_TOO_LONG:
                self._listen_to_everything("nothing but silence comes from it")

    def read_raw(self):
        """(all audio captured since the last call, its rate)"""
        if self.only_game:
            self._follow(time.monotonic())
        if self.all is not None:
            self.last_audio_time = self.all.last_audio_time
            return self.all.read_raw()
        with self._lock:
            chunks, self._raw = self._raw, []
        rate = self.cap.rate if self.cap is not None else 48000
        return (np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)), rate

    def stop(self):
        self._drop()
        if self.all is not None:
            self.all.stop()
