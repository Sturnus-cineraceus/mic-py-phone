"""Offline speech recognition primitives, independent of the audio callback."""

from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from fractions import Fraction
from math import ceil
from pathlib import Path
import queue
import inspect
import threading
from time import perf_counter

from .diagnostics import audio_stats, now

import numpy as np
from scipy.signal import resample_poly


@dataclass(frozen=True)
class TranscriptSegment:
    start: float
    end: float
    text: str
    language: str | None = None
    final: bool = True
    utterance_id: str | None = None
    diagnostics: dict | None = None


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
        self.last_info = None
        self.last_segments = []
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
            self.last_segments = []
            segments, info = self.model.transcribe(
                samples,
                language=language,
                beam_size=5,
                condition_on_previous_text=False,
            )
            self.last_info = dict(
                language=info.language,
                language_probability=getattr(info, "language_probability", None),
            )
            self.last_segments = []
            for segment in segments:
                self.last_segments.append(
                    dict(
                        start=segment.start,
                        end=segment.end,
                        text=segment.text,
                        **{
                            key: getattr(segment, key, None)
                            for key in (
                                "no_speech_prob",
                                "avg_logprob",
                                "compression_ratio",
                                "temperature",
                            )
                        },
                    )
                )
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
        self.on_frame = None
        self.completed = deque()
        self.speech_frames = self.nonspeech_frames = self.preroll = 0

    def feed(self, samples):
        self.pending = np.concatenate(
            (self.pending, np.asarray(samples, dtype=np.float32))
        )
        output = []
        while len(self.pending) >= 480:
            frame, self.pending = self.pending[:480], self.pending[480:]
            speech = self.is_speech(frame)
            if self.on_frame:
                self.on_frame(self.position, bool(speech))
            if self.active:
                self.speech_frames += int(speech)
                self.nonspeech_frames += int(not speech)
                self.active.append(frame)
                self.silence = 0 if speech else self.silence + 1
                if self.silence >= 17 or len(self.active) >= 500:
                    output.append(
                        self._finish("silence" if self.silence >= 17 else "max_length")
                    )
            elif speech:
                self.start = self.position - len(self.pre) * 480
                self.preroll = len(self.pre)
                self.speech_frames, self.nonspeech_frames = 1, len(self.pre)
                self.active = list(self.pre) + [frame]
                self.pre.clear()
                self.silence = 0
            else:
                self.pre.append(frame)
            self.position += 480
        return output

    def _finish(self, reason="flush"):
        data = np.concatenate(self.active)
        result = (self.start / 16000, data)
        self.completed.append(
            dict(
                start_sample=self.start,
                end_sample=self.start + len(data),
                samples=len(data),
                duration=len(data) / 16000,
                speech_frames=self.speech_frames,
                nonspeech_frames=self.nonspeech_frames,
                speech_seconds=self.speech_frames * 0.03,
                preroll_samples=self.preroll * 480,
                trailing_silence_samples=self.silence * 480,
                end_reason=reason,
                **audio_stats(data),
            )
        )
        self.active = []
        self.silence = 0
        return result

    def flush(self, reason="flush"):
        if len(self.pending) and not self.active:
            padded = np.pad(self.pending, (0, 480 - len(self.pending)))
            if self.is_speech(padded):
                self.start = self.position - len(self.pre) * 480
                self.preroll = len(self.pre)
                self.speech_frames, self.nonspeech_frames = 1, len(self.pre)
                self.active = list(self.pre)
                self.active.append(self.pending)
                self.pending = np.empty(0, dtype=np.float32)
        if not self.active:
            return []
        if len(self.pending):
            self.active.append(self.pending)
            self.pending = np.empty(0, dtype=np.float32)
        return [self._finish(reason)]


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
        diagnostics=None,
    ):
        if samplerate <= 0:
            raise ValueError("invalid sample rate")
        self.engine_factory = engine_factory
        self.samplerate = samplerate
        self.language = language
        self.detector_factory = detector_factory
        self.on_result = on_result
        self.diagnostics = diagnostics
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
            if self.diagnostics and hasattr(engine, "model"):
                defaults = {
                    name: parameter.default
                    for name, parameter in inspect.signature(
                        engine.model.transcribe
                    ).parameters.items()
                    if parameter.default is not inspect.Parameter.empty
                }
                defaults.update(
                    language=self.language,
                    beam_size=5,
                    condition_on_previous_text=False,
                )
                self.diagnostics.emit("engine_parameters", parameters=defaults)
            detector = self.detector_factory()
            self.state = "listening"
            resampler = StreamingResampler(self.samplerate)
            expected = 0
            offset = 0.0
            asr_position = 0
            utterance_number = 0
            diag = self.diagnostics

            def configure_detector():
                if diag and diag.detailed and hasattr(detector, "on_frame"):
                    detector.on_frame = lambda position, speech: diag.emit(
                        "vad_frame",
                        asr_sample=round(offset * 16000) + position,
                        speech=speech,
                    )

            configure_detector()

            def feed(samples):
                nonlocal asr_position
                if diag and len(samples):
                    diag.audio(
                        "asr", samples, 16000, round(offset * 16000) + asr_position
                    )
                asr_position += len(samples)
                return detector.feed(samples)

            def recognize(utterances):
                nonlocal utterance_number
                for start, audio in utterances:
                    utterance_number += 1
                    uid = f"u{utterance_number:08}"
                    detail = (
                        detector.completed.popleft()
                        if hasattr(detector, "completed") and detector.completed
                        else {}
                    )
                    base = offset + start
                    if diag:
                        diag.audio(uid, audio, 16000, 0)
                        diag.emit(
                            "utterance",
                            utterance_id=uid,
                            asr_start_sample=round(base * 16000),
                            source_start_sample=round(base * self.samplerate),
                            source_rate=self.samplerate,
                            **detail,
                        )
                    if self._cancel.is_set():
                        return
                    self.state = "recognizing"
                    self.current_utterance_id = uid
                    if diag:
                        diag.emit(
                            "recognition_started",
                            utterance_id=uid,
                            audio_samples=len(audio),
                        )
                    inference_start = perf_counter()
                    inference_wall = now()
                    result_count = 0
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
                            utterance_id=uid,
                            diagnostics=(
                                getattr(engine, "last_segments", [None])[-1]
                                if getattr(engine, "last_segments", None)
                                else None
                            ),
                        )
                        result_count += 1
                        if self.on_result is None:
                            self.results.append(segment)
                        else:
                            self.on_result(segment)
                    if diag:
                        diag.emit(
                            "recognition",
                            utterance_id=uid,
                            inference_started=inference_wall,
                            inference_ended=now(),
                            inference_seconds=perf_counter() - inference_start,
                            returned_segments=len(getattr(engine, "last_segments", []))
                            if hasattr(engine, "last_segments")
                            else result_count,
                            emitted_segments=result_count,
                            info=getattr(engine, "last_info", None),
                            segments=getattr(engine, "last_segments", None),
                        )
                    self.state = "listening"

            def flush(reason="flush"):
                recognize(feed(resampler.flush()))
                recognize(
                    detector.flush(reason)
                    if isinstance(detector, UtteranceDetector)
                    else detector.flush()
                )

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
                if diag and diag.detailed:
                    diag.emit(
                        "input",
                        position=position,
                        samples=len(block),
                        samplerate=self.samplerate,
                        queue_wait_ms=(perf_counter() - queued) * 1000,
                        **audio_stats(block),
                    )
                if position != expected:
                    if diag:
                        diag.emit(
                            "input_gap",
                            expected=expected,
                            actual=position,
                            missing_samples=position - expected,
                        )
                    flush("input_gap")
                    detector = self.detector_factory()
                    resampler = StreamingResampler(self.samplerate)
                    offset = position / self.samplerate
                    asr_position = 0
                    configure_detector()
                expected = position + len(block)
                mono = block.mean(axis=1) if block.ndim > 1 else block
                for samples in resampler.feed(mono):
                    recognize(feed(samples))
            if not self._cancel.is_set():
                flush(getattr(self, "flush_reason", "eof_or_stop"))
        except Exception as exc:
            self.error = str(exc)
            if self.diagnostics:
                self.diagnostics.emit(
                    "recognition_error",
                    utterance_id=getattr(self, "current_utterance_id", None),
                    error=self.error,
                )
        finally:
            if self.diagnostics:
                self.diagnostics.emit(
                    "worker_finished",
                    cancelled=self._cancel.is_set(),
                    submitted_end_sample=self._position,
                    processed_end_sample=locals().get("expected"),
                    dropped_blocks=self.dropped,
                    error=self.error,
                )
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
