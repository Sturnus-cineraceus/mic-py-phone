"""Offline speech recognition primitives, independent of the audio callback."""

from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from fractions import Fraction
from math import ceil
from pathlib import Path
import queue
import threading
from time import perf_counter

import numpy as np
from scipy.signal import resample_poly


@dataclass(frozen=True)
class TranscriptSegment:
    start: float
    end: float
    text: str
    language: str | None = None
    final: bool = True


class TranscriptionEngine(ABC):
    @abstractmethod
    def transcribe(self, samples, language):
        """Return iterable of (start, end, text) relative to the utterance."""

    def close(self):
        """Release engine resources."""


class FasterWhisperEngine(TranscriptionEngine):
    def __init__(self, model_path, device="cpu"):
        # Import and model loading are deliberately delayed until explicitly enabled.
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError("faster-whisper をインストールしてください") from exc

        model_path = Path(model_path).resolve()
        if not (model_path / "tokenizer.json").is_file():
            raise ValueError("tokenizer.json がありません")

        self.device = device
        try:
            self.model = WhisperModel(
                str(model_path),
                device=device,
                compute_type="int8" if device == "cpu" else "float16",
                cpu_threads=4,
                local_files_only=True,
            )
        except RuntimeError as exc:
            self._raise_device_error(exc)

    def transcribe(self, samples, language):
        try:
            segments, info = self.model.transcribe(
                samples,
                language=language,
                beam_size=5,
                condition_on_previous_text=False,
            )
            for segment in segments:
                text = segment.text.strip()
                if text:
                    yield segment.start, segment.end, text, info.language
        except RuntimeError as exc:
            self._raise_device_error(exc)

    def _raise_device_error(self, exc):
        if self.device == "cuda":
            message = str(exc).lower()
            if any(
                term in message
                for term in (
                    "out of memory",
                    "cudaerrormemoryallocation",
                    "failed to allocate",
                )
            ):
                raise RuntimeError(
                    "GPU メモリが不足しています。CPU または軽いモデルを選んでください"
                ) from exc
            if any(
                term in message
                for term in ("cublas", "cudnn", "cuda driver", "cuda failed")
            ):
                raise RuntimeError(
                    f"CUDA の実行に失敗しました。CUDA・cuDNN を確認するか CPU を選んでください ({exc})"
                ) from exc
        raise exc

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
        if len(self.pending) and not self.active:
            padded = np.pad(self.pending, (0, 480 - len(self.pending)))
            if self.is_speech(padded):
                self.start = self.position - len(self.pre) * 480
                self.active = list(self.pre)
                self.active.append(self.pending)
                self.pending = np.empty(0, dtype=np.float32)
        if not self.active:
            return []
        if len(self.pending):
            self.active.append(self.pending)
            self.pending = np.empty(0, dtype=np.float32)
        return [self._finish()]


class StreamingResampler:
    """Keep the polyphase filter's real context at internal boundaries."""

    def __init__(self, samplerate):
        ratio = Fraction(16000, samplerate)
        self.up, self.down = ratio.numerator, ratio.denominator
        self.step = samplerate
        # upfirdn aligns output to multiples of down on the upsampled grid.
        # Round source context to down so the same phase is used on each window.
        half_width = 10 * max(self.up, self.down)
        self.context = (
            0
            if self.up == self.down
            else ceil(half_width / (self.up * self.down)) * self.down
        )
        self.left = np.empty(0, dtype=np.float32)
        self.pending = np.empty(0, dtype=np.float32)

    def _convert(self, length, right):
        samples = np.concatenate((self.left, self.pending[: length + right]))
        output = resample_poly(samples, self.up, self.down)
        start = len(self.left) * self.up // self.down
        count = (length * self.up + self.down - 1) // self.down
        if self.context:
            self.left = samples[
                len(self.left) + length - self.context : len(self.left) + length
            ].copy()
        self.pending = self.pending[length:]
        return output[start : start + count]

    def feed(self, mono):
        if not self.context:
            yield mono
            return
        self.pending = np.concatenate((self.pending, mono))
        while len(self.pending) >= self.step + self.context:
            yield self._convert(self.step, self.context)

    def flush(self):
        return (
            self._convert(len(self.pending), 0) if len(self.pending) else self.pending
        )


class TranscriptionWorker:
    """Bounded, non-blocking frame submission; worker drains and flushes on stop."""

    def __init__(
        self,
        engine_factory,
        samplerate,
        language="ja",
        max_queue=128,
        detector_factory=UtteranceDetector,
        on_result=None,
    ):
        if samplerate <= 0:
            raise ValueError("invalid sample rate")
        self.engine_factory = engine_factory
        self.samplerate = samplerate
        self.language = language
        self.detector_factory = detector_factory
        self.on_result = on_result
        self.queue = queue.Queue(maxsize=max_queue)
        self.results = deque(maxlen=10000)
        self.dropped = 0
        self.queue_peak = 0
        self.queue_wait_ms = 0.0
        self.error = None
        self.state = "idle"
        self._lock = threading.Lock()
        self._thread = None
        self._accepting = False
        self._cancel = threading.Event()
        self._position = 0

    def start(self):
        if self._thread is not None:
            raise RuntimeError("worker already started")
        self._accepting = True
        self.state = "loading"
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def submit(self, samples, *, wait=False, stop=None, position=None):
        if position is None:
            position = self._position
        self._position = position + len(samples)
        block = (position, np.asarray(samples, dtype=np.float32).copy())
        while True:
            if self._enqueue(block, wait=wait):
                return True
            if not wait or not self._accepting or (stop is not None and stop.is_set()):
                return False
            self._cancel.wait(0.01)

    def _enqueue(self, block, *, wait):
        with self._lock:
            if not self._accepting:
                return False
            try:
                self.queue.put_nowait((*block, perf_counter()))
                self.queue_peak = max(self.queue_peak, self.queue.qsize())
                return True
            except queue.Full:
                if not wait:
                    self.dropped += 1
                return False

    def finish(self, *, cancel=False):
        with self._lock:
            self._accepting = False
            if cancel:
                self._cancel.set()

    @property
    def alive(self):
        return self._thread is not None and self._thread.is_alive()

    def stop(self, timeout=None, *, cancel=False):
        self.finish(cancel=cancel)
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
            resampler = StreamingResampler(self.samplerate)
            expected = 0
            offset = 0.0

            def recognize(utterances):
                for start, audio in utterances:
                    if self._cancel.is_set():
                        return
                    self.state = "recognizing"
                    for begin, end, text, *language in engine.transcribe(
                        audio, self.language
                    ):
                        if self._cancel.is_set():
                            return
                        base = offset + start
                        limit = len(audio) / 16000
                        segment = TranscriptSegment(
                            base + max(0, min(begin, limit)),
                            base + max(0, min(max(end, begin), limit)),
                            text,
                            language[0] if language else self.language,
                        )
                        if self.on_result is None:
                            self.results.append(segment)
                        else:
                            self.on_result(segment)
                    self.state = "listening"

            def flush():
                recognize(detector.feed(resampler.flush()))
                recognize(detector.flush())

            while not self._cancel.is_set():
                try:
                    position, block, queued = self.queue.get(timeout=0.05)
                    self.queue_wait_ms = max(
                        self.queue_wait_ms, (perf_counter() - queued) * 1000
                    )
                except queue.Empty:
                    if not self._accepting:
                        break
                    continue
                if position != expected:
                    flush()
                    detector = self.detector_factory()
                    resampler = StreamingResampler(self.samplerate)
                    offset = position / self.samplerate
                expected = position + len(block)
                mono = block.mean(axis=1) if block.ndim > 1 else block
                for samples in resampler.feed(mono):
                    recognize(detector.feed(samples))
            if not self._cancel.is_set():
                flush()
        except Exception as exc:
            self.error = str(exc)
        finally:
            self.finish()
            try:
                if engine is not None:
                    engine.close()
            except Exception as exc:
                self.error = self.error or str(exc)
            while not self.queue.empty():
                self.queue.get_nowait()
            self.state = (
                "error"
                if self.error
                else "cancelled"
                if self._cancel.is_set()
                else "stopped"
            )
