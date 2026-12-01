# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

from typing import Any, Dict, Optional
import copy
import threading
import numpy as np
from ..dsp.processors import (
    GateProcessor,
    HighpassProcessor,
    CompressorProcessor,
    DeHissProcessor,
    PeakLimiter,
)


class BypassPipeline:
    """Audio chain; settings are adopted by the audio thread at block boundaries."""

    stages = (
        ("_hpf", "hpf", HighpassProcessor, {"cutoff": ("cutoff_hz", 80.0)}),
        (
            "_gate",
            "gate",
            GateProcessor,
            {
                "threshold": ("threshold_db", -40.0),
                "attack_ms": ("attack_ms", 10.0),
                "release_ms": ("release_ms", 100.0),
            },
        ),
        (
            "_comp",
            "compressor",
            CompressorProcessor,
            {
                "threshold": ("threshold_db", -24.0),
                "ratio": ("ratio", 4.0),
                "attack_ms": ("attack_ms", 10.0),
                "release_ms": ("release_ms", 120.0),
                "makeup_db": ("makeup_db", 0.0),
            },
        ),
        (
            "_dehiss",
            "dehiss",
            DeHissProcessor,
            {"strength": ("strength", 0.5), "lpf_hz": ("lpf_hz", 9000.0)},
        ),
    )

    def __init__(
        self,
        samplerate: Optional[int] = None,
        channels: Optional[int] = None,
        settings: Optional[Dict] = None,
    ):
        self.samplerate = int(samplerate or 44100)
        self.channels = int(channels or 1)
        self.settings = copy.deepcopy(settings or {})
        self._pending = None
        self._settings_lock = threading.Lock()
        self._running = False
        self._last_input_level = self._last_output_level = 0.0
        self._input_peak = self._output_peak = 0.0
        self._pre_limiter_peak = 0.0
        self._clip_count = 0
        self._limiter = PeakLimiter(self.samplerate, self.channels)
        for attribute, _, _, _ in self.stages:
            setattr(self, attribute, None)
        self._configure(self.settings)

    def _configure(self, settings):
        self.gain = 10.0 ** (float(settings.get("gain_db", 0.0)) / 20.0)
        for attr, key, cls, mapping in self.stages:
            cfg = settings.get(key) or {}
            if not cfg.get("enabled", False):
                setattr(self, attr, None)
                continue
            params = {
                name: float(cfg.get(source, default))
                for name, (source, default) in mapping.items()
            }
            processor = getattr(self, attr)
            if processor is None:
                processor = cls(
                    samplerate=self.samplerate, channels=self.channels, **params
                )
                setattr(self, attr, processor)
            else:
                processor.set_params(**params)
        self._active_stages = tuple(
            processor
            for attribute, _, _, _ in self.stages
            if (processor := getattr(self, attribute)) is not None
        )

    def start(self):
        self._running = True

    def stop(self):
        self._running = False

    def apply_settings(self, settings_snapshot: Dict[str, Any]):
        snapshot = copy.deepcopy(settings_snapshot or {})
        with self._settings_lock:
            self._pending = snapshot

    def apply_snapshot(self, snapshot):
        self.apply_settings(snapshot)

    def snapshot(self):
        with self._settings_lock:
            return copy.deepcopy(
                self._pending if self._pending is not None else self.settings
            )

    @property
    def adjustments_enabled(self):
        return bool(self._active_stages) or self.gain != 1.0

    def process_frame(self, frames):
        if frames is None:
            return frames
        pending = None
        if self._settings_lock.acquire(blocking=False):
            try:
                pending, self._pending = self._pending, None
            finally:
                self._settings_lock.release()
        if pending is not None:
            self._configure(pending)
            self.settings = pending
        f = np.asarray(frames, dtype=np.float32)
        if f.ndim == 1:
            f = f.reshape(-1, 1)
        if not f.size:
            return f
        self._last_input_level = float(np.sqrt(np.mean(np.square(f, dtype=np.float64))))
        self._input_peak = float(np.max(np.abs(f)))
        for processor in self._active_stages:
            f = processor.process(f)
        f = f * self.gain
        magnitude = np.abs(f)
        self._pre_limiter_peak = float(np.max(magnitude))
        self._clip_count += int(np.count_nonzero(magnitude > 1.0))
        f = self._limiter.process(f)
        self._last_output_level = float(
            np.sqrt(np.mean(np.square(f, dtype=np.float64)))
        )
        self._output_peak = float(np.max(np.abs(f)))
        return f

    def get_levels(self):
        return {
            "input_rms": self._last_input_level,
            "output_rms": self._last_output_level,
            "input_peak": self._input_peak,
            "output_peak": self._output_peak,
            "pre_limiter_peak": self._pre_limiter_peak,
            "output_clip_samples": self._clip_count,
        }
