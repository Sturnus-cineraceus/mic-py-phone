# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Output-only pitch and formant processing. One engine per enabled stream."""

import ctypes as ct
import logging
import sys
import weakref
from functools import lru_cache
from time import perf_counter_ns

import numpy as np

from ..paths import RESOURCE_ROOT
from .processors import PeakLimiter


@lru_cache(maxsize=1)
def _library():
    directory = (
        RESOURCE_ROOT
        if getattr(sys, "frozen", False)
        else RESOURCE_ROOT / "build/voice"
    )
    dll = ct.CDLL(str(directory / "pymic_voice.dll"))
    dll.voice_create.argtypes = [ct.c_int, ct.c_int, ct.POINTER(ct.c_int)]
    dll.voice_create.restype = ct.c_void_p
    dll.voice_destroy.argtypes = [ct.c_void_p]
    dll.voice_destroy.restype = None
    dll.voice_process.argtypes = [
        ct.c_void_p,
        ct.c_void_p,
        ct.c_void_p,
        ct.c_int,
        ct.c_float,
        ct.c_float,
    ]
    dll.voice_process.restype = ct.c_int
    return dll


class Stretch:
    def __init__(self, rate, channels):
        if rate < 1000 or not 1 <= channels <= 256:
            raise ValueError("変声エンジンのサンプルレートまたはチャネル数が不正です")
        self.channels = channels
        self.dll = _library()
        latency = ct.c_int()
        self.handle = self.dll.voice_create(rate, channels, ct.byref(latency))
        if not self.handle:
            raise RuntimeError("変声エンジンを初期化できません")
        weakref.finalize(self, self.dll.voice_destroy, self.handle)
        self.latency = latency.value

    def process(self, frames, pitch, formant):
        source = np.ascontiguousarray(frames, dtype=np.float32)
        if source.ndim != 2 or source.shape[1] != self.channels:
            raise ValueError("変声エンジンの入力チャネル数が一致しません")
        result = np.empty_like(source)
        if not self.dll.voice_process(
            self.handle,
            source.ctypes.data,
            result.ctypes.data,
            len(source),
            pitch,
            formant,
        ):
            raise RuntimeError("音声の変換に失敗しました")
        return result


class VoiceOutput:
    def __init__(self, rate, channels, settings):
        self.engine = Stretch(rate, channels)
        self.delay = np.zeros((self.engine.latency, channels), dtype=np.float32)
        self.warmup = self.engine.latency
        self.fade = max(1, rate // 100)
        self.level = 0
        self.mix = settings["wet"] / 100
        self.limiter = PeakLimiter(rate, channels)
        self.error = None
        self.elapsed_ms = 0.0

    def process(self, frames, settings):
        enabled = settings["enabled"]
        if self.error or (not enabled and self.level == 0) or not len(frames):
            return frames
        start = perf_counter_ns()
        try:
            wet = self.engine.process(frames, settings["pitch"], settings["formant"])
            history = np.concatenate((self.delay, frames))
            dry = history[: len(frames)]
            self.delay[:] = history[len(frames) :]
            indices = np.arange(1, len(frames) + 1, dtype=np.float32)
            target = settings["wet"] / 100
            mix = self.mix + np.clip(
                np.float32(target - self.mix), -indices / self.fade, indices / self.fade
            )
            self.mix = float(mix[-1])
            blend = dry + mix[:, None] * (wet - dry)
            progress = indices - self.warmup if enabled else -indices
            self.warmup = max(0, self.warmup - len(frames))
            level = np.clip(self.level + progress, 0, self.fade)
            self.level = int(level[-1])
            output = frames + (level / self.fade)[:, None] * (blend - frames)
            return self.limiter.process(output)
        except Exception as exc:
            self.error = str(exc)
            return frames
        finally:
            self.elapsed_ms = (perf_counter_ns() - start) / 1e6


class VoiceRoute:
    """Control thread publishes an engine/settings pair; callback takes one reference."""

    def __init__(self, settings):
        self.format = None
        self.current = None, settings
        self.init_error = None

    def configure(self, settings):
        engine, previous = self.current
        self.init_error = None
        if (
            self.format
            and settings["enabled"]
            and (
                engine is None
                or engine.error
                or (not previous["enabled"] and engine.level == 0)
            )
        ):
            try:
                engine = VoiceOutput(*self.format, settings)
            except Exception as exc:
                self.init_error = str(exc)
                logging.getLogger(__name__).warning(
                    "Voice initialization failed: %s", exc
                )
                settings = {**settings, "enabled": False}
                engine = None
        self.current = engine, settings

    def start(self, rate, channels):
        self.format = rate, channels
        self.configure(self.settings())

    def stop(self):
        settings = self.settings()
        self.format = None
        self.current = None, settings

    def settings(self):
        engine, settings = self.current
        return (
            {**settings, "enabled": False}
            if engine and engine.error
            else settings.copy()
        )

    def process(self, frames):
        engine, settings = self.current
        return engine.process(frames, settings) if engine else frames

    def status(self):
        engine, settings = self.current
        error = self.init_error or (engine.error if engine else None)
        return dict(
            **self.settings(),
            active=bool(engine and settings["enabled"] and not error),
            error=error,
            engine="Signalsmith Stretch 1.3.2",
            latency_samples=engine.engine.latency if engine else 0,
            processing_ms=engine.elapsed_ms if engine else 0.0,
        )
