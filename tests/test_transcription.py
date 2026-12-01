# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import threading
import time
from types import SimpleNamespace
import wave

import numpy as np
import pytest

from pymic.audio.sources import AudioFileSource
import pymic.transcription.engine as engine_module
from pymic.transcription.engine import FasterWhisperEngine, MockTranscriptionEngine
from pymic.transcription.worker import TranscriptionWorker
from pymic.transcription.vad import UtteranceDetector


def _whisper_engine(*segments):
    options = SimpleNamespace(no_speech_threshold=0.6, log_prob_threshold=-1.0)
    info = SimpleNamespace(language="ja", transcription_options=options)
    engine = FasterWhisperEngine.__new__(FasterWhisperEngine)
    engine.model = SimpleNamespace(transcribe=lambda *args, **kwargs: (segments, info))
    return engine


def _whisper_candidate(start, end, text, no_speech_prob):
    return SimpleNamespace(
        start=start,
        end=end,
        text=text,
        no_speech_prob=no_speech_prob,
        avg_logprob=-0.8,
        compression_ratio=0.8,
        temperature=0.0,
    )


def test_silero_checks_only_conflicting_candidates_and_logs_rejected_text(monkeypatch):
    calls = []

    def probabilities(audio):
        calls.append(audio)
        return np.array([0.1, 0.8, 0.1, 0.1])

    monkeypatch.setattr(engine_module, "_silero_probabilities", probabilities)
    engine = _whisper_engine(
        _whisper_candidate(0.0, 0.032, "打音の誤字幕", 0.8),
        _whisper_candidate(0.032, 0.064, "こんにちは", 0.8),
        _whisper_candidate(0.064, 0.128, "テスト", 0.6),
    )
    events = []
    diag = SimpleNamespace(emit=lambda kind, **data: events.append((kind, data)))
    worker = TranscriptionWorker(lambda: engine, 16000, diagnostics=diag)
    worker._recognize(engine, "u00000001", 1.0, np.zeros(2048, dtype=np.float32))

    assert len(calls) == 1
    assert [s.text for s in worker.results] == ["こんにちは", "テスト"]
    kind, recognition = events[-1]
    assert kind == "recognition"
    assert recognition["returned_segments"] == 3
    assert recognition["emitted_segments"] == 2
    rejected, supported, ordinary = recognition["segments"]
    assert rejected["text"] == "打音の誤字幕"
    assert rejected["speech_verification"]["reason"] == "silero_no_speech"
    assert supported["speech_verification"]["reason"] == "silero_detected_speech"
    assert "speech_verification" not in ordinary


def test_silero_failure_preserves_subtitle_and_reports_reason(monkeypatch):
    def unavailable(_audio):
        raise OSError("model unavailable")

    monkeypatch.setattr(engine_module, "_silero_probabilities", unavailable)
    engine = _whisper_engine(_whisper_candidate(0.0, 0.032, "はい", 0.8))
    assert list(engine.transcribe(np.zeros(512, dtype=np.float32), "ja")) == [
        (0.0, 0.032, "はい", "ja")
    ]
    assert engine.last_segments[0]["speech_verification"] == {
        "decision": "kept",
        "reason": "silero_error",
        "error": "model unavailable",
    }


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


@pytest.mark.parametrize("cancel", [False, True])
def test_worker_consumes_audio_during_inference(cancel):
    inference_started = threading.Event()
    release_inference = threading.Event()
    second_utterance_read = threading.Event()
    frames_read = 0

    def is_speech(frame):
        nonlocal frames_read
        frames_read += 1
        if frames_read == 36:
            second_utterance_read.set()
        return bool(frame[0])

    class BlockingEngine(MockTranscriptionEngine):
        calls = 0

        def transcribe(self, samples, language):
            self.calls += 1
            if self.calls == 1:
                inference_started.set()
                assert release_inference.wait(5)
            return super().transcribe(samples, language)

    engine = BlockingEngine()
    worker = TranscriptionWorker(
        lambda: engine,
        16000,
        max_queue=1,
        detector_factory=lambda: UtteranceDetector(is_speech),
    )
    utterance = np.zeros(18 * 480, dtype=np.float32)
    utterance[:480] = 0.5
    worker.start()
    try:
        assert worker.submit(utterance)
        assert inference_started.wait(2)
        assert worker.submit(utterance)
        assert second_utterance_read.wait(2)
        assert worker.dropped == 0
        worker.finish(cancel=cancel)
    finally:
        release_inference.set()
        assert worker.stop(5)

    assert engine.closed
    assert worker.error is None
    if cancel:
        assert worker.state == "cancelled"
        assert engine.calls == 1
        assert not worker.results
    else:
        assert engine.calls == 2
        assert [segment.start for segment in worker.results] == [0.0, 0.54]
