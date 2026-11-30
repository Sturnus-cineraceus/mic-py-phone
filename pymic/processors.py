# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

from typing import Optional
import numpy as np
from scipy.signal import lfilter
from pedalboard import Compressor, NoiseGate


class Processor:
    def __init__(self, samplerate=44100, channels=1, **params):
        self.samplerate, self.channels, self.params = samplerate, channels, params

    def set_params(self, **params):
        self.params.update(params)

    def process(self, frames):
        return frames


class PeakLimiter(Processor):
    """Channel-linked peak protection with immediate attack and exponential release."""

    def __init__(self, samplerate, channels, ceiling=0.99):
        super().__init__(samplerate, channels)
        self.ceiling = np.float32(ceiling)
        self._attenuation = 0.0
        self._exponent = 1 / (0.08 * samplerate)

    def process(self, frames):
        peaks = np.max(np.abs(frames), axis=1)
        if self._attenuation == 0.0 and np.max(peaks) <= self.ceiling:
            return frames
        limited = np.empty_like(frames)
        # Bound the exponential's range for unusually large offline blocks.
        step = self.samplerate
        for start in range(0, len(frames), step):
            block = peaks[start : start + step]
            scale = np.exp(self._exponent * np.arange(1, len(block) + 1))
            threshold = 1.0 - self.ceiling / np.maximum(block, self.ceiling)
            attenuation = (
                np.maximum.accumulate(np.maximum(threshold * scale, self._attenuation))
                / scale
            )
            self._attenuation = attenuation[-1]
            limited[start : start + len(block)] = frames[start : start + len(block)] * (
                1.0 - attenuation[:, None]
            )
        return limited


class _Dynamics(Processor):
    def process(self, frames):
        f = np.asarray(frames, dtype=np.float32)
        if not f.size:
            return f
        # Pedalboard accepts channels x samples; reset=False carries envelope state.
        result = self._effect(np.ascontiguousarray(f.T), self.samplerate, reset=False)
        return np.asarray(result.T, dtype=np.float32)


class GateProcessor(_Dynamics):
    def __init__(
        self,
        samplerate=44100,
        channels=1,
        threshold=-40.0,
        attack_ms=10.0,
        release_ms=100.0,
        **params,
    ):
        super().__init__(samplerate, channels, **params)
        self._effect = NoiseGate(
            threshold_db=threshold,
            ratio=10.0,
            attack_ms=attack_ms,
            release_ms=release_ms,
        )
        self.threshold = threshold

    def set_params(self, threshold=None, attack_ms=None, release_ms=None, **params):
        if threshold is not None:
            self.threshold = threshold
            self._effect.threshold_db = threshold
        if attack_ms is not None:
            self._effect.attack_ms = max(0.1, attack_ms)
        if release_ms is not None:
            self._effect.release_ms = max(0.1, release_ms)
        super().set_params(**params)


class CompressorProcessor(_Dynamics):
    def __init__(
        self,
        samplerate=44100,
        channels=1,
        ratio=2.0,
        threshold=-20.0,
        attack_ms=10.0,
        release_ms=120.0,
        makeup_db=0.0,
        **params,
    ):
        super().__init__(samplerate, channels, **params)
        self._effect = Compressor(
            threshold_db=threshold,
            ratio=max(1.0, ratio),
            attack_ms=attack_ms,
            release_ms=release_ms,
        )
        self.threshold, self.ratio, self.makeup_db = threshold, ratio, makeup_db

    def set_params(
        self,
        ratio=None,
        threshold=None,
        attack_ms=None,
        release_ms=None,
        makeup_db=None,
        **params,
    ):
        if threshold is not None:
            self.threshold = threshold
            self._effect.threshold_db = threshold
        if ratio is not None:
            self.ratio = ratio
            self._effect.ratio = max(1.0, ratio)
        if attack_ms is not None:
            self._effect.attack_ms = max(0.1, attack_ms)
        if release_ms is not None:
            self._effect.release_ms = max(0.1, release_ms)
        if makeup_db is not None:
            self.makeup_db = makeup_db
        super().set_params(**params)

    def process(self, frames):
        return super().process(frames) * (10.0 ** (self.makeup_db / 20.0))


class HighpassProcessor(Processor):
    def __init__(self, samplerate=44100, channels=1, cutoff=80.0, **params):
        super().__init__(samplerate, channels, **params)
        self.cutoff = cutoff
        self._zi = np.zeros((1, channels), dtype=np.float32)

    def set_params(self, cutoff: Optional[float] = None, **params):
        if cutoff is not None:
            self.cutoff = cutoff
        super().set_params(**params)

    def process(self, frames):
        f = np.asarray(frames, dtype=np.float32)
        if not f.size:
            return f
        cutoff = max(1.0, min(self.cutoff, self.samplerate / 2 - 1))
        alpha = self.samplerate / (self.samplerate + 2 * np.pi * cutoff)
        out, self._zi = lfilter([alpha, -alpha], [1, -alpha], f, axis=0, zi=self._zi)
        return out.astype(np.float32)


class DeHissProcessor(Processor):
    """A mild low-pass blend, not a speech noise suppressor."""

    def __init__(
        self, samplerate=44100, channels=1, strength=0.5, lpf_hz=9000.0, **params
    ):
        super().__init__(samplerate, channels, **params)
        self.strength, self.lpf_hz = strength, lpf_hz
        self._zi = np.zeros((1, channels), dtype=np.float32)

    def set_params(self, strength=None, lpf_hz=None, **params):
        if strength is not None:
            self.strength = strength
        if lpf_hz is not None:
            self.lpf_hz = lpf_hz
        super().set_params(**params)

    def process(self, frames):
        f = np.asarray(frames, dtype=np.float32)
        if not f.size:
            return f
        cutoff = max(100.0, min(self.lpf_hz, self.samplerate / 2 - 1))
        alpha = 1 - np.exp(-2 * np.pi * cutoff / self.samplerate)
        filtered, self._zi = lfilter([alpha], [1, -(1 - alpha)], f, axis=0, zi=self._zi)
        strength = np.clip(self.strength, 0, 1)
        return (f * (1 - strength) + filtered * strength).astype(np.float32)
