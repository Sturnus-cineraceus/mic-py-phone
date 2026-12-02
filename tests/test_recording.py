# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import time
import wave

import av
import numpy as np
import pytest

from pymic.audio.sinks import SinkManager
from pymic.recording import Recorder, RecorderSink


def test_unregister_drains_and_broadcast_isolated():
    mgr = SinkManager()
    received = []

    def consume(x):
        time.sleep(0.001)
        received.append(x.copy())

    sid = mgr.register(consume, maxsize=100, broadcast=False)["id"]
    mgr.dispatch(np.ones((10, 1)))
    for i in range(40):
        mgr.dispatch(np.full((10, 1), i), sid=sid)
    result = mgr.unregister(sid)
    assert result["metrics"] == {"dropped": 0, "processed": 40, "errors": 0}
    assert [int(x[0, 0]) for x in received] == list(range(40))


def test_start_failure_is_reported_and_cleaned_up(tmp_path, monkeypatch):
    mgr = SinkManager()
    recorder = Recorder(mgr)

    def fail(**kwargs):
        raise RuntimeError("device unavailable")

    monkeypatch.setattr("pymic.recording.audio_device.create_input_stream", fail)
    result = recorder.start(str(tmp_path / "x.mp3"), 44100, 1, device=7)
    assert "device unavailable" in result["error"]
    assert not recorder.is_recording() and not mgr.has_sinks()


def test_failed_conversion_keeps_wav(tmp_path, monkeypatch):
    def fail(source, destination):
        raise RuntimeError("conversion failed")

    monkeypatch.setattr("pymic.recording.encode_mp3", fail)
    sink = RecorderSink(str(tmp_path / "x.mp3"))
    sink.consume(np.ones((100, 1), np.float32) * 0.2)
    result = sink.stop()
    sink._conversion_thread.join(timeout=2)
    assert not sink._conversion_thread.is_alive()
    assert __import__("os").path.exists(result["wav_path"])
    with wave.open(result["wav_path"], "rb") as wav:
        assert wav.getnframes() == 100


@pytest.mark.parametrize(
    ("rate", "channels", "output_rate", "layout"),
    [
        (44100, 1, 44100, "mono"),
        (48000, 2, 48000, "stereo"),
        (96000, 4, 48000, "stereo"),
    ],
)
def test_mp3_output_preserves_recording(tmp_path, rate, channels, output_rate, layout):
    path = tmp_path / "recording.mp3"
    sink = RecorderSink(str(path), rate, channels)
    signal = 0.2 * np.sin(2 * np.pi * 440 * np.arange(rate // 10) / rate)
    sink.consume(np.repeat(signal[:, np.newaxis], channels, axis=1))

    assert sink.stop()["converting"]
    sink._conversion_thread.join(timeout=5)
    assert not sink._conversion_thread.is_alive()
    assert sink.conversion_error is None
    with av.open(path) as mp3:
        frames = list(mp3.decode(audio=0))
    assert frames[0].sample_rate == output_rate
    assert frames[0].layout.name == layout
    assert sum(frame.samples for frame in frames) == output_rate // 10
    assert any(np.max(np.abs(frame.to_ndarray())) > 0.05 for frame in frames)
    assert list(tmp_path.iterdir()) == [path]


def test_wav_output_preserves_frames(tmp_path):
    path = tmp_path / "x.wav"
    sink = RecorderSink(str(path))
    sink.consume(np.ones((123, 1), np.float32))
    assert sink.stop()["path"] == str(path)
    with wave.open(str(path), "rb") as wav:
        assert wav.getnframes() == 123


def test_recorder_end_to_end_uses_selected_device_and_drains(tmp_path, monkeypatch):
    mgr = SinkManager()
    recorder = Recorder(mgr)
    seen = {}

    class Stream:
        def start(self):
            for i in range(30):
                seen["callback"](np.full((20, 1), 0.25, np.float32), 20, None, None)

        def stop(self):
            pass

        def close(self):
            pass

    def create(**kwargs):
        seen.update(kwargs)
        return Stream()

    monkeypatch.setattr("pymic.recording.audio_device.create_input_stream", create)
    clock = [12.0]
    monkeypatch.setattr("pymic.recording.monotonic", lambda: clock[0])
    path = tmp_path / "test.wav"
    assert recorder.start(str(path), 48000, 1, device=3)["ok"]
    assert recorder.elapsed_seconds() == 0
    clock[0] += 5.5
    assert recorder.elapsed_seconds() == 5.5
    result = recorder.stop()
    clock[0] += 5
    assert result["record_elapsed_seconds"] == recorder.elapsed_seconds() == 5.5
    assert seen["device"] == 3 and result["metrics"]["dropped"] == 0
    assert not recorder.is_recording()
    with wave.open(str(path), "rb") as wav:
        assert wav.getnframes() == 600
