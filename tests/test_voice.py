# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest.mock import Mock
import sys

import numpy as np
import pytest

from pymic.api import Api
from pymic.audio.bypass import BypassController
from pymic.config.presets import voice_settings
from pymic.config.settings import SettingsManager
from pymic.dsp.voice import VoiceOutput, VoiceRoute


native = pytest.mark.skipif(sys.platform != "win32", reason="Windows x64 DSP")
RATE = 48000


def render(signal, step=480, **params):
    settings = voice_settings({"enabled": True, **params})
    output = VoiceOutput(RATE, signal.shape[1], settings)
    result = np.concatenate(
        [
            output.process(signal[i : i + step], settings)
            for i in range(0, len(signal), step)
        ]
    )
    assert output.error is None and result.shape == signal.shape
    assert result.dtype == np.float32
    return result, output.engine.latency


def tone(freq, n=RATE * 2):
    return (0.25 * np.sin(2 * np.pi * freq * np.arange(n) / RATE)).astype("f")[:, None]


def peak_hz(signal):
    return np.argmax(abs(np.fft.rfft(signal[-RATE:, 0] * np.hanning(RATE))))


@native
@pytest.mark.parametrize("pitch", [-12, 4, 12])
def test_native_pitch_and_continuity(pitch):
    signal = tone(220)
    output, _ = render(signal, pitch=pitch)
    split, _ = render(signal, 137, pitch=pitch)
    np.testing.assert_allclose(output, split, atol=2e-5)
    assert peak_hz(output) == pytest.approx(220 * 2 ** (pitch / 12), abs=4)


@native
def test_formant_moves_resonance_of_harmonic_voice():
    signal = np.zeros((RATE * 2, 1), dtype="f")
    for harmonic in range(1, 34):
        freq = harmonic * 120
        signal += tone(freq) * (0.05 + np.exp(-0.5 * ((freq - 900) / 135) ** 2))
    signal *= 0.4 / np.max(abs(signal))
    peaks = [peak_hz(render(signal, formant=f)[0]) for f in (-40, 0, 40)]
    assert peaks[0] < peaks[1] < peaks[2]
    assert all(p % 120 == 0 for p in peaks)


@native
def test_mix_latency_stereo_silence_and_ceiling():
    signal = np.column_stack((tone(220), tone(331)))
    dry, latency = render(signal, wet=0, pitch=4)
    wet, _ = render(signal, pitch=4)
    mix, _ = render(signal, wet=37, pitch=4)
    np.testing.assert_allclose(
        dry[-RATE:], signal[-RATE - latency : -latency], atol=1e-6
    )
    np.testing.assert_allclose(
        mix[-RATE:], 0.63 * dry[-RATE:] + 0.37 * wet[-RATE:], atol=1e-6
    )
    assert not render(np.zeros_like(signal), pitch=-12, formant=-50)[0].any()
    assert abs(render(signal * 8, pitch=12, formant=50)[0]).max() <= 0.99001


@native
def test_live_toggle_restart_and_failure(monkeypatch):
    off = voice_settings({})
    on = {**off, "enabled": True, "pitch": 4}
    route = VoiceRoute(off)
    route.start(RATE, 1)
    block = tone(220, 480)
    assert route.process(block) is block
    route.configure(on)
    engine, _ = route.current
    for _ in range(12):
        route.process(block)
    route.configure({**on, "formant": -20})
    assert route.current[0] is engine
    route.configure(off)
    route.process(block)
    assert route.process(block) is block
    route.configure(on)
    route.stop()
    assert not route.status()["active"]
    route.start(RATE, 1)
    assert route.status()["active"] and route.current[0] is not engine
    monkeypatch.setattr(
        route.current[0].engine, "process", Mock(side_effect=RuntimeError("DSP"))
    )
    assert route.process(block) is block
    assert not route.status()["enabled"] and route.status()["error"] == "DSP"


def test_engine_init_failure_allows_unmodified_audio(monkeypatch):
    monkeypatch.setattr("pymic.dsp.voice.Stretch", Mock(side_effect=OSError("DLL")))
    route = VoiceRoute(voice_settings({"enabled": True}))
    route.start(44100, 2)
    block = np.ones((17, 2), dtype="f")
    assert route.process(block) is block
    assert route.status()["error"] == "DLL" and not route.settings()["enabled"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("pitch", 13),
        ("formant", -51),
        ("wet", 101),
        ("pitch", float("nan")),
        ("enabled", 1),
        ("formant", "2"),
        ("wet", False),
    ],
)
def test_invalid_voice_params(field, value):
    with pytest.raises(ValueError):
        voice_settings({field: value})


def test_settings_and_preset_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(
        SettingsManager,
        "__init__",
        lambda self: setattr(self, "_settings_path", tmp_path / "settings.json"),
    )
    api = Api()
    cfg = voice_settings({"enabled": True, "pitch": -12, "formant": 50, "wet": 0})
    assert api.voice(cfg)["enabled"]
    assert api.save_settings()["ok"]
    loaded = Api()
    assert loaded._collect_settings()["voice"] == {**cfg, "enabled": False}
    assert loaded.load_settings()["ok"]
    assert loaded._collect_settings()["voice"] == cfg
    assert api.preset("create", {"name": "Test"})["ok"]
    api.voice({"pitch": 3})
    assert api.preset("update", {"selected": "Test"})["ok"]
    path = tmp_path / "export.json"
    api._presets.export_file("Test", path)
    api._presets.edit("Test")
    api._presets.import_file(path)
    api.reset_settings()
    assert api.preset("apply", {"selected": "Test"})["ok"]
    assert api._collect_settings()["voice"] == {**cfg, "pitch": 3}
    api._settings_manager.save({"gain_db": 0})
    assert api.load_settings()["ok"]
    assert api._collect_settings()["voice"] == voice_settings({})


@native
def test_duplex_asr_and_recording_receive_original_timeline(monkeypatch):
    sink = Mock()
    controller = BypassController(sink, lambda: {})
    create = Mock()
    monkeypatch.setattr("pymic.audio.device.create_stream", create)
    monkeypatch.setattr(
        "pymic.audio.device.query_device",
        lambda _: dict(
            default_samplerate=RATE, max_input_channels=1, max_output_channels=1
        ),
    )
    controller.voice.configure(voice_settings({"enabled": True, "pitch": 4}))
    assert controller.start(1, 2)["running"]
    capture = []
    controller.attach_source(capture.append)
    signal = tone(220)
    output = np.empty_like(signal)
    callback = create.call_args.kwargs["callback"]
    for i in range(0, len(signal), 480):
        callback(signal[i : i + 480], output[i : i + 480], 480, None, None)
    np.testing.assert_array_equal(np.concatenate([f.samples for f in capture]), signal)
    np.testing.assert_array_equal(
        np.concatenate([c.args[0] for c in sink.dispatch.call_args_list]), signal
    )
    assert [f.position for f in capture] == list(range(0, len(signal), 480))
    assert peak_hz(output) == pytest.approx(277, abs=4)
    controller.stop()
