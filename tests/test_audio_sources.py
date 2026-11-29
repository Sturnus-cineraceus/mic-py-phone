import threading
import wave

import numpy as np
import pytest

from pymic.audio_sources import AudioFileSource, TestSignalSource
from pymic.pipeline import BypassPipeline
from pymic.sink_manager import SinkManager


def test_wav_blocks_pipeline_sink_and_restart(tmp_path):
    path = tmp_path / 'input.wav'
    expected = np.arange(-500, 500, dtype=np.int16)
    with wave.open(str(path), 'wb') as f:
        f.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        f.writeframes(expected.astype('<i2').tobytes())
    source = AudioFileSource(path, 137)
    for _ in range(2):
        received = []
        manager = SinkManager()
        sid = manager.register(received.append, maxsize=100)['id']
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
        assert manager.unregister(sid)['metrics']['dropped'] == 0
        assert result == [('eof', None)]
        np.testing.assert_array_equal(np.concatenate(received).ravel(), expected.astype(np.float32) / 32768)
    assert [f.position for f in source.frames()] == list(range(0, 1000, 137))


def test_signals_and_cancel():
    for kind in ('sine', 'silence', 'impulse', 'step', 'noise'):
        source = TestSignalSource(kind, 1, samplerate=1000, blocksize=31)
        first = np.concatenate([x.samples for x in source.frames()])
        second = np.concatenate([x.samples for x in source.frames()])
        np.testing.assert_array_equal(first, second)
        assert first.shape == (1000, 1)
    source = TestSignalSource('silence', 5, samplerate=1000, blocksize=10)
    done = threading.Event()
    result = []
    source.start(lambda frame: None, lambda reason, error: (result.append(reason), done.set()), realtime=True)
    source.stop()
    assert done.wait(1) and result == ['stopped']


def test_empty_and_invalid_file(tmp_path):
    path = tmp_path / 'empty.wav'
    with wave.open(str(path), 'wb') as f:
        f.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
    assert list(AudioFileSource(path).frames()) == []
    path.write_bytes(b'not a wav')
    done = threading.Event()
    result = []
    source = AudioFileSource(path)
    source.start(lambda frame: None, lambda reason, error: (result.append((reason, error)), done.set()))
    assert done.wait(5)
    assert result[0][0] == 'error' and result[0][1] is not None
    source.stop()
