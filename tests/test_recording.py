import subprocess
import time
import wave
import numpy as np
from pymic.sink_manager import SinkManager
from pymic.recorder import Recorder, RecorderSink


def test_unregister_drains_and_broadcast_isolated():
    mgr = SinkManager()
    received = []
    def consume(x):
        time.sleep(.001)
        received.append(x.copy())
    sid = mgr.register(consume, maxsize=100, broadcast=False)['id']
    mgr.dispatch(np.ones((10, 1)))
    for i in range(40):
        mgr.dispatch(np.full((10, 1), i), sid=sid)
    result = mgr.unregister(sid)
    assert result['metrics'] == {'dropped': 0, 'processed': 40, 'errors': 0}
    assert [int(x[0, 0]) for x in received] == list(range(40))


def test_start_failure_is_reported_and_cleaned_up(tmp_path, monkeypatch):
    mgr = SinkManager()
    recorder = Recorder(mgr)
    def fail(**kwargs):
        raise RuntimeError('device unavailable')
    monkeypatch.setattr('pymic.recorder.audio_device.create_input_stream', fail)
    result = recorder.start(str(tmp_path / 'x.mp3'), 44100, 1, device=7)
    assert 'device unavailable' in result['error']
    assert not recorder.is_recording() and not mgr.has_sinks()


def test_failed_conversion_keeps_wav(tmp_path, monkeypatch):
    monkeypatch.setattr('pymic.recorder.subprocess.run', lambda *a, **k: subprocess.CompletedProcess(a, 1, b'', b'failed'))
    sink = RecorderSink(str(tmp_path / 'x.mp3'))
    sink.consume(np.ones((100, 1), np.float32) * .2)
    result = sink.stop()
    # Conversion runs on a non-daemon thread; wait for the mocked job to finish.
    time.sleep(.1)
    assert (tmp_path / result['wav_path'].split('\\')[-1]).exists()
    with wave.open(result['wav_path'], 'rb') as wav:
        assert wav.getnframes() == 100


def test_wav_output_preserves_frames(tmp_path):
    path = tmp_path / 'x.wav'
    sink = RecorderSink(str(path))
    sink.consume(np.ones((123, 1), np.float32))
    assert sink.stop()['path'] == str(path
    )
    with wave.open(str(path), 'rb') as wav:
        assert wav.getnframes() == 123
