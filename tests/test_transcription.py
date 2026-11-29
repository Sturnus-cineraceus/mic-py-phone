import time
import wave

import numpy as np

from pymic.audio_sources import AudioFileSource
from pymic.transcription import (
    MockTranscriptionEngine,
    TranscriptionWorker,
    UtteranceDetector,
)


def test_wav_worker_flushes_and_releases(tmp_path):
    path = tmp_path / "speech.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        wav.writeframes((np.ones(4000) * 12000).astype("<i2").tobytes())
    engine = MockTranscriptionEngine()
    worker = TranscriptionWorker(
        lambda: engine, 8000, detector_factory=lambda: UtteranceDetector(lambda _: True)
    )
    worker.start()
    for frame in AudioFileSource(path).frames():
        assert worker.submit(frame.samples)
    assert worker.stop(5)
    assert worker.error is None
    assert worker.results[0].text == "テスト"
    assert abs(worker.results[0].end - 0.5) < 0.01
    assert engine.closed
    assert not worker.submit(np.zeros(10))


def test_queue_full_is_nonblocking_and_reported():
    worker = TranscriptionWorker(lambda: MockTranscriptionEngine(), 16000, max_queue=1)
    worker._accepting = True
    assert worker.submit(np.zeros(10))
    before = time.monotonic()
    assert not worker.submit(np.zeros(10))
    assert time.monotonic() - before < 0.1
    assert worker.dropped == 1


def test_engine_error_releases_resources():
    class BadEngine(MockTranscriptionEngine):
        def transcribe(self, samples, language):
            raise RuntimeError("recognition failed")

    engine = BadEngine()
    worker = TranscriptionWorker(
        lambda: engine,
        16000,
        detector_factory=lambda: UtteranceDetector(lambda _: True),
    )
    worker.start()
    worker.submit(np.ones(16000, dtype=np.float32))
    assert worker.stop(5)
    assert worker.state == "error"
    assert worker.error == "recognition failed"
    assert engine.closed


def test_gap_preserves_original_timestamps():
    worker = TranscriptionWorker(
        MockTranscriptionEngine,
        16000,
        detector_factory=lambda: UtteranceDetector(lambda _: True),
    )
    worker.start()
    assert worker.submit(np.ones(480, dtype=np.float32), position=0)
    assert worker.submit(np.ones(480, dtype=np.float32), position=16000)
    assert worker.stop(5)
    assert [(segment.start, segment.end) for segment in worker.results] == [
        (0.0, 0.03),
        (1.0, 1.03),
    ]
