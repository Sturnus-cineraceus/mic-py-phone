"""Offline speech recognition primitives, independent of the audio callback."""

from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
import queue
import threading

import numpy as np
from scipy.signal import resample_poly


@dataclass(frozen=True)
class TranscriptSegment:
    start: float
    end: float
    text: str
    language: str | None = None


class TranscriptionEngine(ABC):
    @abstractmethod
    def transcribe(self, samples, language):
        """Return iterable of (start, end, text) relative to the utterance."""

    def close(self):
        """Release engine resources."""


class FasterWhisperEngine(TranscriptionEngine):
    def __init__(self, model_path):
        # Import and model loading are deliberately delayed until explicitly enabled.
        from faster_whisper import WhisperModel

        self.model = WhisperModel(
            str(Path(model_path).resolve()),
            device="cpu",
            compute_type="int8",
            cpu_threads=4,
            local_files_only=True,
        )

    def transcribe(self, samples, language):
        segments, _ = self.model.transcribe(samples, language=language, beam_size=5)
        return [(s.start, s.end, s.text.strip()) for s in segments]

    def close(self):
        self.model = None


class MockTranscriptionEngine(TranscriptionEngine):
    def __init__(self, text="テスト"):
        self.text = text
        self.closed = False

    def transcribe(self, samples, language):
        return [(0.0, len(samples) / 16000, self.text)]

    def close(self):
        self.closed = True


class UtteranceDetector:
    """WebRTC VAD at 16 kHz with 300 ms pre-roll, 510 ms silence and 15 s limit."""

    def __init__(self, is_speech=None):
        if is_speech is None:
            import webrtcvad

            vad = webrtcvad.Vad(2)

            def is_speech(frame):
                return vad.is_speech(
                    (np.clip(frame, -1, 1) * 32767).astype("<i2").tobytes(), 16000
                )

        self.is_speech = is_speech
        self.pending = np.empty(0, dtype=np.float32)
        self.pre = deque(maxlen=10)
        self.active = []
        self.silence = 0
        self.position = 0
        self.start = 0

    def feed(self, samples):
        self.pending = np.concatenate(
            (self.pending, np.asarray(samples, dtype=np.float32))
        )
        output = []
        while len(self.pending) >= 480:
            frame, self.pending = self.pending[:480], self.pending[480:]
            speech = self.is_speech(frame)
            if self.active:
                self.active.append(frame)
                self.silence = 0 if speech else self.silence + 1
                if self.silence >= 17 or len(self.active) >= 500:
                    output.append(self._finish())
            elif speech:
                self.start = self.position - len(self.pre) * 480
                self.active = list(self.pre) + [frame]
                self.pre.clear()
                self.silence = 0
            else:
                self.pre.append(frame)
            self.position += 480
        return output

    def _finish(self):
        data = np.concatenate(self.active)
        result = (self.start / 16000, data)
        self.active = []
        self.silence = 0
        return result

    def flush(self):
        if not self.active:
            return []
        if len(self.pending):
            self.active.append(self.pending)
            self.pending = np.empty(0, dtype=np.float32)
        return [self._finish()]


class TranscriptionWorker:
    """Bounded, non-blocking frame submission; worker drains and flushes on stop."""

    def __init__(
        self,
        engine_factory,
        samplerate,
        language="ja",
        max_queue=128,
        detector_factory=UtteranceDetector,
    ):
        if samplerate <= 0:
            raise ValueError("invalid sample rate")
        self.engine_factory = engine_factory
        self.samplerate = samplerate
        self.language = language
        self.detector_factory = detector_factory
        self.queue = queue.Queue(maxsize=max_queue)
        self.results = []
        self.dropped = 0
        self.error = None
        self.state = "idle"
        self._lock = threading.Lock()
        self._thread = None
        self._accepting = False

    def start(self):
        if self._thread is not None:
            raise RuntimeError("worker already started")
        self._accepting = True
        self.state = "loading"
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def submit(self, samples):
        with self._lock:
            if not self._accepting:
                return False
            try:
                self.queue.put_nowait(np.asarray(samples, dtype=np.float32).copy())
                return True
            except queue.Full:
                self.dropped += 1
                return False

    def stop(self, timeout=None):
        with self._lock:
            self._accepting = False
        if self._thread is not None:
            self._thread.join(timeout)
            return not self._thread.is_alive()
        return True

    def _run(self):
        engine = None
        try:
            engine = self.engine_factory()
            detector = self.detector_factory()
            self.state = "listening"
            ratio = Fraction(16000, self.samplerate)
            # Carry source samples across blocks, so resampling boundaries are stable.
            chunks = []
            count = 0

            def recognize(utterances):
                for start, audio in utterances:
                    self.state = "recognizing"
                    for begin, end, text in engine.transcribe(audio, self.language):
                        self.results.append(
                            TranscriptSegment(
                                start + begin, start + end, text, self.language
                            )
                        )
                    self.state = "listening"

            while True:
                try:
                    block = self.queue.get(timeout=0.05)
                except queue.Empty:
                    if not self._accepting:
                        break
                    continue
                mono = block.mean(axis=1) if block.ndim > 1 else block
                chunks.append(mono)
                count += len(mono)
                # Process full seconds; polyphase resampling has a small boundary transient.
                while count >= self.samplerate:
                    joined = np.concatenate(chunks)
                    part, remainder = (
                        joined[: self.samplerate],
                        joined[self.samplerate :],
                    )
                    chunks = [remainder]
                    count = len(remainder)
                    recognize(
                        detector.feed(
                            resample_poly(
                                part, ratio.numerator, ratio.denominator
                            ).astype(np.float32)
                        )
                    )
            if count:
                recognize(
                    detector.feed(
                        resample_poly(
                            np.concatenate(chunks), ratio.numerator, ratio.denominator
                        ).astype(np.float32)
                    )
                )
            recognize(detector.flush())
        except Exception as exc:
            self.error = str(exc)
        finally:
            if engine is not None:
                engine.close()
            self.state = "error" if self.error else "stopped"
