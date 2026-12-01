# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import numpy as np
import pytest
from pymic.dsp.processors import (
    GateProcessor,
    HighpassProcessor,
    CompressorProcessor,
    DeHissProcessor,
)
from pymic.audio.pipeline import BypassPipeline


def signal():
    t = np.arange(48000) / 48000
    return (0.3 * np.sin(2 * np.pi * 1000 * t)).astype(np.float32)[:, None]


@pytest.mark.parametrize(
    "cls", [GateProcessor, HighpassProcessor, CompressorProcessor, DeHissProcessor]
)
def test_block_splitting_preserves_state(cls):
    x = signal()
    whole = cls(samplerate=48000, channels=1).process(x)
    proc = cls(samplerate=48000, channels=1)
    pieces = np.concatenate([proc.process(block) for block in np.array_split(x, 97)])
    np.testing.assert_allclose(pieces, whole, atol=2e-6, rtol=2e-5)
    assert np.isfinite(pieces).all()


def test_gate_preserves_sine_zero_crossings_after_opening():
    x = signal()
    y = GateProcessor(samplerate=48000, threshold=-30).process(x)
    assert np.max(np.abs(y[-4800:] - x[-4800:])) < 0.002


def test_compressor_settles_without_waveshaping():
    x = signal()
    y = CompressorProcessor(samplerate=48000, threshold=-30, ratio=4).process(x)
    tail = y[-4800:, 0]
    spectrum = np.abs(np.fft.rfft(tail))
    assert spectrum[300] / spectrum[100] < 0.02
    assert np.sqrt(np.mean(tail**2)) < np.sqrt(np.mean(x[-4800:] ** 2))


def test_highpass_reduces_dc():
    x = np.full((4800, 1), 0.5, np.float32)
    assert abs(HighpassProcessor(samplerate=48000).process(x)[-1, 0]) < 0.001


def test_gain_meter_records_pre_limiter_peak_and_protects_output():
    p = BypassPipeline(settings={"gain_db": 6.020599913})
    y = p.process_frame(np.full((100, 1), 0.6, np.float32))
    assert np.allclose(y, 0.99)
    assert p.get_levels()["output_clip_samples"] == 100
    assert p.get_levels()["pre_limiter_peak"] == pytest.approx(1.2)
    assert p.get_levels()["output_rms"] == pytest.approx(0.99)


def test_limiter_is_channel_linked_and_block_invariant():
    x = np.column_stack((signal()[:, 0] * 6, signal()[:, 0] * 2))
    x[32000:] *= 0.25
    whole = BypassPipeline(48000, 2).process_frame(x)
    pipeline = BypassPipeline(48000, 2)
    blocks = np.concatenate(
        [pipeline.process_frame(chunk) for chunk in np.array_split(x, 77)]
    )
    np.testing.assert_allclose(blocks, whole, atol=1e-7)
    np.testing.assert_allclose(whole[:, 0], 3 * whole[:, 1], atol=2e-7)
    assert np.max(np.abs(whole)) <= 0.990001


def test_setting_change_retains_filter_state_and_applies_parameters():
    p = BypassPipeline(
        samplerate=48000, settings={"hpf": {"enabled": True, "cutoff_hz": 80}}
    )
    x = np.ones((1024, 1), np.float32)
    p.process_frame(x)
    hpf = p._hpf
    p.apply_settings(
        {
            "gain_db": 3,
            "hpf": {"enabled": True, "cutoff_hz": 80},
            "compressor": {
                "enabled": True,
                "attack_ms": 20,
                "release_ms": 150,
                "makeup_db": 2,
            },
        }
    )
    y = p.process_frame(x)
    assert p._hpf is hpf
    assert abs(y[0, 0]) < 0.001
    assert p._comp.makeup_db == 2
    assert p._comp._effect.attack_ms == pytest.approx(20)
