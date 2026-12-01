# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Bounded audio submission and background speech recognition."""

import inspect
import queue
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from time import perf_counter

import numpy as np

from ..audio.metrics import audio_stats
from .resampler import StreamingResampler
from .vad import UtteranceDetector


@dataclass(frozen=True)
class TranscriptSegment:
    start: float
    end: float
    text: str
    language: str | None = None
    final: bool = True
    utterance_id: str | None = None
    diagnostics: dict | None = None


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

    def _record_error(self, exc, utterance_id=None):
        with self._lock:
            if self.error is not None:
                return
            self.error = str(exc) or type(exc).__name__
            self._accepting = False
        if self.diagnostics:
            self.diagnostics.emit(
                "recognition_error", utterance_id=utterance_id, error=self.error
            )

    def _recognize(self, engine, uid, base, audio):
        diag = self.diagnostics
        if diag:
            diag.emit("recognition_started", utterance_id=uid, audio_samples=len(audio))
        inference_start = perf_counter()
        inference_wall = datetime.now().astimezone().isoformat()
        result_count = 0
        limit = len(audio) / 16000
        for begin, end, text, *language in engine.transcribe(audio, self.language):
            if self._cancel.is_set() or self.error is not None:
                return
            segments = getattr(engine, "last_segments", None)
            segment = TranscriptSegment(
                base + max(0, min(begin, limit)),
                base + max(0, min(max(end, begin), limit)),
                text,
                language[0] if language else self.language,
                utterance_id=uid,
                diagnostics=segments[-1] if segments else None,
            )
            result_count += 1
            if self.on_result is None:
                self.results.append(segment)
            else:
                self.on_result(segment)
        if diag:
            segments = getattr(engine, "last_segments", None)
            diag.emit(
                "recognition",
                utterance_id=uid,
                inference_started=inference_wall,
                inference_ended=datetime.now().astimezone().isoformat(),
                inference_seconds=perf_counter() - inference_start,
                returned_segments=len(segments)
                if segments is not None
                else result_count,
                emitted_segments=result_count,
                info=getattr(engine, "last_info", None),
                segments=segments,
            )

    def _run_inference(self, engine, pending, capture_done):
        uid = None
        try:
            while not self._cancel.is_set() and self.error is None:
                try:
                    uid, base, audio = pending.get(timeout=0.05)
                except queue.Empty:
                    if capture_done.is_set() and pending.empty():
                        break
                    continue
                if self._cancel.is_set() or self.error is not None:
                    break
                self.state = "recognizing"
                self._recognize(engine, uid, base, audio)
                self.state = "listening"
        except Exception as exc:
            self._record_error(exc, uid)

    def _run(self):
        engine = inference_thread = None
        diag = self.diagnostics
        expected = None
        # Long inference can build a backlog of complete utterances. Bound its
        # memory use and apply backpressure only when that backlog is full.
        pending = queue.Queue(maxsize=16)
        capture_done = threading.Event()
        try:
            engine = self.engine_factory()
            if diag and hasattr(engine, "model"):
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
                diag.emit("engine_parameters", parameters=defaults)
            detector = self.detector_factory()
            resampler = StreamingResampler(self.samplerate)
            expected = 0
            offset = 0.0
            asr_position = 0
            utterance_number = 0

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

            def queue_utterances(utterances):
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
                    while not self._cancel.is_set() and self.error is None:
                        try:
                            pending.put((uid, base, audio), timeout=0.05)
                            break
                        except queue.Full:
                            continue
                    else:
                        return

            def flush(reason="flush"):
                queue_utterances(feed(resampler.flush()))
                queue_utterances(
                    detector.flush(reason)
                    if isinstance(detector, UtteranceDetector)
                    else detector.flush()
                )

            self.state = "listening"
            inference_thread = threading.Thread(
                target=self._run_inference,
                args=(engine, pending, capture_done),
                daemon=True,
            )
            inference_thread.start()
            while not self._cancel.is_set() and self.error is None:
                try:
                    position, block, queued = self.queue.get(timeout=0.05)
                except queue.Empty:
                    if not self._accepting and self.queue.empty():
                        break
                    continue
                wait_ms = (perf_counter() - queued) * 1000
                self.queue_wait_ms = max(self.queue_wait_ms, wait_ms)
                if diag and diag.detailed:
                    diag.emit(
                        "input",
                        position=position,
                        samples=len(block),
                        samplerate=self.samplerate,
                        queue_wait_ms=wait_ms,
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
                    queue_utterances(feed(samples))
            if not self._cancel.is_set() and self.error is None:
                flush(getattr(self, "flush_reason", "eof_or_stop"))
        except Exception as exc:
            self._record_error(exc)
        finally:
            self.finish()
            capture_done.set()
            if inference_thread is not None and inference_thread.ident is not None:
                inference_thread.join()
            try:
                if engine is not None:
                    engine.close()
            except Exception as exc:
                self._record_error(exc)
            while not self.queue.empty():
                self.queue.get_nowait()
            if diag:
                diag.emit(
                    "worker_finished",
                    cancelled=self._cancel.is_set(),
                    submitted_end_sample=self._position,
                    processed_end_sample=expected,
                    dropped_blocks=self.dropped,
                    error=self.error,
                )
            self.state = (
                "error"
                if self.error is not None
                else "cancelled"
                if self._cancel.is_set()
                else "stopped"
            )
