# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import threading
import wave

import numpy as np
import pytest

from pymic.audio.sources import AudioFileSource, MicrophoneSource, TestSignalSource
from pymic.audio.pipeline import BypassPipeline
from pymic.audio.sinks import SinkManager


def test_wav_blocks_pipeline_sink_and_restart(tmp_path):
    path = tmp_path / "input.wav"
    expected = np.arange(-500, 500, dtype=np.int16)
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        f.writeframes(expected.astype("<i2").tobytes())
    source = AudioFileSource(path, 137)
    for _ in range(2):
        received = []
        manager = SinkManager()
        sid = manager.register(received.append, maxsize=100)["id"]
        pipeline = BypassPipeline(16000, 1, {})
        done = threading.Event()
        result = []

        def receive(frame):
            manager.dispatch(pipeline.process_frame(frame.samples), sid=sid)

        def finished(reason, error):
            result.append((reason, error))
            done.set()

        source.start(receive, finished)
        assert done.wait(5)
        source.stop()
        assert manager.unregister(sid)["metrics"]["dropped"] == 0
        assert result == [("eof", None)]
        np.testing.assert_array_equal(
            np.concatenate(received).ravel(), expected.astype(np.float32) / 32768
        )
    assert [f.position for f in source.frames()] == list(range(0, 1000, 137))


def test_signals_and_cancel():
    for kind in ("sine", "silence", "impulse", "step", "noise"):
        source = TestSignalSource(kind, 1, samplerate=1000, blocksize=31)
        first = np.concatenate([x.samples for x in source.frames()])
        second = np.concatenate([x.samples for x in source.frames()])
        np.testing.assert_array_equal(first, second)
        assert first.shape == (1000, 1)
    source = TestSignalSource("silence", 5, samplerate=1000, blocksize=10)
    done = threading.Event()
    result = []
    source.start(
        lambda frame: None,
        lambda reason, error: (result.append(reason), done.set()),
        realtime=True,
    )
    source.stop()
    assert done.wait(1) and result == ["stopped"]


def test_empty_and_invalid_file(tmp_path):
    path = tmp_path / "empty.wav"
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
    assert list(AudioFileSource(path).frames()) == []
    path.write_bytes(b"not a wav")
    done = threading.Event()
    result = []
    source = AudioFileSource(path)
    source.start(
        lambda frame: None,
        lambda reason, error: (result.append((reason, error)), done.set()),
    )
    assert done.wait(5)
    assert result[0][0] == "error" and result[0][1] is not None
    source.stop()


@pytest.mark.parametrize("fail", [False, True])
def test_microphone_callback_contract_and_cleanup(monkeypatch, fail):
    samples = np.array([[0.25, -0.25], [0.5, 0.125]], dtype=np.float32)
    frames = []
    reasons = []
    captured = threading.Event()
    finished = threading.Event()

    class Stream:
        active = False
        closed = False

        def start(self):
            if fail:
                raise OSError("device disappeared")
            self.active = True
            self.callback(samples, 2, None, None)
            self.callback(samples, 2, None, None)
            captured.set()

        def stop(self):
            self.active = False

        def close(self):
            self.closed = True

    stream = Stream()

    def create_stream(device, samplerate, channels, dtype, callback):
        assert (device, samplerate, channels, dtype) == (3, 48000, 2, "float32")
        stream.callback = callback
        return stream

    def complete(reason, error):
        reasons.append((reason, error))
        finished.set()

    monkeypatch.setattr("pymic.audio.device.create_input_stream", create_stream)
    monkeypatch.setattr(
        "pymic.audio.device.query_device",
        lambda _: {"default_samplerate": 48000, "max_input_channels": 2},
    )
    source = MicrophoneSource(3)
    source.start(frames.append, complete)
    if not fail:
        assert captured.wait(5)
        source.request_stop()
    assert finished.wait(5)
    source.stop()
    assert stream.closed and not stream.active
    if fail:
        assert reasons[0][0] == "error" and isinstance(reasons[0][1], OSError)
    else:
        assert reasons == [("stopped", None)]
        assert [frame.position for frame in frames] == [0, 2]
        assert frames[-1].timestamp == 2 / 48000
        assert frames[-1].channels == 2
        np.testing.assert_array_equal(frames[-1].samples, samples)
        assert not np.shares_memory(frames[-1].samples, samples)
