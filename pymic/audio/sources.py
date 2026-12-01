# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Device-independent, block-oriented audio sources.

Frames are owned float32 arrays in (frames, channels) order. Positions are
sample-frame offsets from the beginning of each run. Callbacks run on the
source worker; consumers must not retain mutable buffers shared with others.
"""

from dataclasses import dataclass, replace
import queue
from contextlib import ExitStack
import threading
import time
import wave

import numpy as np

from . import device as audio_device


@dataclass(frozen=True)
class AudioFrame:
    samples: np.ndarray
    samplerate: int
    position: int
    raw: np.ndarray | None = None
    status: dict | None = None
    processing_ms: float | None = None
    dsp_settings: dict | None = None
    adc_time: float | None = None

    @property
    def channels(self):
        return self.samples.shape[1]

    @property
    def timestamp(self):
        return self.position / self.samplerate


class AudioSource:
    """Restartable worker. Completion callback receives (reason, error)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None

    def start(self, on_frame, on_finished, *, realtime=False):
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise RuntimeError("source already running")
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._run, args=(on_frame, on_finished, realtime), daemon=True
            )
            self._thread.start()

    def stop(self):
        with self._lock:
            self.request_stop()
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join()

    def request_stop(self):
        self._stop.set()

    @property
    def alive(self):
        return self._thread is not None and self._thread.is_alive()

    def _run(self, on_frame, on_finished, realtime):
        reason, error = "eof", None
        started = time.monotonic()
        try:
            received = False
            for frame in self.frames():
                if self._stop.is_set():
                    break
                if realtime:
                    delay = (
                        started + frame.position / frame.samplerate - time.monotonic()
                    )
                    if delay > 0 and self._stop.wait(delay):
                        break
                on_frame(frame)
                received = True
            if self._stop.is_set():
                reason = "stopped"
            elif not received and isinstance(self, AudioFileSource):
                raise ValueError("WAV に音声フレームがありません")
        except Exception as exc:
            reason, error = "error", exc
        on_finished(reason, error)

    def frames(self):
        raise NotImplementedError


class MicrophoneSource(AudioSource):
    """Capture using PortAudio or subscribe to an existing duplex stream."""

    def __init__(self, device, bypass=None):
        super().__init__()
        self.device = device
        self.bypass = bypass
        self.samplerate = None
        self.channels = None

    def prepare(self):
        if self.bypass is not None:
            self.samplerate = self.bypass.samplerate
        else:
            info = audio_device.query_device(self.device)
            self.samplerate = int(info["default_samplerate"])
            self.channels = min(2, int(info["max_input_channels"]))
            if self.channels < 1:
                raise ValueError("選択されたデバイスに音声入力チャンネルがありません")

    def _run(self, on_frame, on_finished, realtime):
        stream = None
        subscribed = False
        error = None
        resources = ExitStack()
        try:
            if self.bypass is not None:
                pending = queue.Queue(maxsize=8)

                def enqueue(frame):
                    # PortAudio owns the input block until the callback returns.
                    if not pending.full():
                        pending.put_nowait(
                            replace(
                                frame,
                                samples=frame.samples.copy(),
                                raw=frame.raw.copy(),
                            )
                        )

                self.bypass.attach_source(enqueue)
                subscribed = True
                stream = self.bypass.stream
            else:
                resources.enter_context(audio_device.input_thread())
                if self.samplerate is None:
                    self.prepare()
                rate = self.samplerate
                position = 0

                def capture(indata, frames, time_info, status):
                    nonlocal position, error
                    try:
                        on_frame(
                            AudioFrame(
                                indata.copy(),
                                rate,
                                position,
                                adc_time=getattr(time_info, "inputBufferAdcTime", None),
                                status={
                                    key: bool(getattr(status, key, False))
                                    for key in ("input_underflow", "input_overflow")
                                },
                            )
                        )
                        position += frames
                    except Exception as exc:
                        error = exc
                        self.request_stop()

                stream = audio_device.create_input_stream(
                    device=self.device,
                    samplerate=rate,
                    channels=self.channels,
                    dtype="float32",
                    callback=capture,
                )
                stream.start()
            while not self._stop.is_set():
                if not stream.active:
                    raise RuntimeError("マイク入力が停止しました")
                if subscribed:
                    try:
                        frame = pending.get(timeout=0.05)
                    except queue.Empty:
                        continue
                    on_frame(frame)
                else:
                    self._stop.wait(0.05)
        except Exception as exc:
            error = exc
        finally:
            if subscribed:
                self.bypass.detach_source()
            elif stream is not None:
                try:
                    if stream.active:
                        stream.stop()
                except Exception as exc:
                    error = error or exc
                try:
                    stream.close()
                except Exception as exc:
                    error = error or exc
            resources.close()
            on_finished("error" if error else "stopped", error)


class AudioFileSource(AudioSource):
    """Read uncompressed PCM WAV incrementally (8, 16, 24 or 32 bit)."""

    def __init__(self, path, blocksize=1024):
        super().__init__()
        if blocksize <= 0:
            raise ValueError("blocksize must be positive")
        self.path, self.blocksize = path, blocksize

    def frames(self):
        with wave.open(str(self.path), "rb") as wav:
            channels, rate, width = (
                wav.getnchannels(),
                wav.getframerate(),
                wav.getsampwidth(),
            )
            if (
                wav.getcomptype() != "NONE"
                or width not in (1, 2, 3, 4)
                or rate <= 0
                or channels <= 0
            ):
                raise ValueError("unsupported WAV format")
            position = 0
            total = wav.getnframes()
            while True:
                raw = wav.readframes(self.blocksize)
                if not raw:
                    if position < total:
                        raise ValueError("truncated WAV data")
                    break
                if len(raw) % (channels * width):
                    raise ValueError("truncated WAV frame")
                if width == 1:
                    samples = (
                        np.frombuffer(raw, np.uint8).astype(np.float32) - 128
                    ) / 128
                elif width == 3:
                    b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
                    values = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
                    samples = ((values ^ 0x800000) - 0x800000).astype(
                        np.float32
                    ) / 8388608
                else:
                    samples = np.frombuffer(raw, dtype="<i%d" % width).astype(
                        np.float32
                    ) / float(2 ** (width * 8 - 1))
                samples = samples.reshape(-1, channels)
                yield AudioFrame(samples, rate, position)
                position += len(samples)


class TestSignalSource(AudioSource):
    __test__ = False

    def __init__(
        self,
        kind,
        duration,
        samplerate=16000,
        channels=1,
        blocksize=1024,
        frequency=440,
        seed=0,
    ):
        super().__init__()
        if kind not in ("sine", "silence", "impulse", "step", "noise"):
            raise ValueError("unknown signal")
        if duration < 0 or samplerate <= 0 or channels <= 0 or blocksize <= 0:
            raise ValueError("invalid signal dimensions")
        self.kind, self.duration, self.samplerate = kind, duration, samplerate
        self.channels, self.blocksize, self.frequency, self.seed = (
            channels,
            blocksize,
            frequency,
            seed,
        )

    def frames(self):
        total = int(self.duration * self.samplerate)
        rng = np.random.default_rng(self.seed)
        for position in range(0, total, self.blocksize):
            n = min(self.blocksize, total - position)
            indices = np.arange(position, position + n)
            if self.kind == "sine":
                data = np.sin(2 * np.pi * self.frequency * indices / self.samplerate)
            elif self.kind == "impulse":
                data = (indices == 0).astype(float)
            elif self.kind == "step":
                data = (indices >= total // 2).astype(float)
            elif self.kind == "noise":
                data = rng.uniform(-1, 1, n)
            else:
                data = np.zeros(n)
            samples = np.repeat(data.astype(np.float32)[:, None], self.channels, axis=1)
            yield AudioFrame(samples, self.samplerate, position)
