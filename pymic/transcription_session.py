# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Application lifecycle for a single local transcription session."""

from collections import deque
from dataclasses import asdict
import json
import logging
import threading
from time import perf_counter

from .diagnostics import DiagnosticSession, timestamp

from .audio_sources import MicrophoneSource
from .pipeline import BypassPipeline
from .transcription import FasterWhisperEngine, TranscriptionWorker


class TranscriptionSession:
    def __init__(
        self, engine_factory=FasterWhisperEngine, worker_factory=TranscriptionWorker
    ):
        self.engine_factory = engine_factory
        self.worker_factory = worker_factory
        self.meter_pipeline = None
        self.source = None
        self.worker = None
        self.thread = None
        self.state = "idle"
        self.error = None
        self._stop = threading.Event()
        self._cancel = threading.Event()
        self._source_done = threading.Event()
        self._result_lock = threading.Lock()
        self.on_subtitle = None
        self._results = deque(maxlen=10000)
        self._next_id = 1
        self._first_id = 1
        self._evicted = 0
        self.diagnostics = None

    @property
    def active(self):
        return self.thread is not None and self.thread.is_alive()

    def start(
        self, source, model_loader, language, device, settings, *, recording=None
    ):
        if self.active:
            raise ValueError("現在の文字起こしが終了するまでお待ちください")
        self.diagnostics = DiagnosticSession(**recording) if recording else None
        self.source = source
        self.worker = None
        self.state, self.error = "loading", None
        self._stop.clear()
        self._cancel.clear()
        self._source_done.clear()
        self.clear()
        self.thread = threading.Thread(
            target=self._run,
            args=(model_loader, language, device, settings),
            daemon=True,
        )
        self.thread.start()

    def stop(self, *, cancel=False):
        if self.active:
            with self._result_lock:
                self._stop.set()
                if self.on_subtitle:
                    self.on_subtitle("")
            if cancel:
                self._cancel.set()
            try:
                self.source.request_stop()
            except Exception as exc:
                self._cleanup_error("音声入力の停止要求", exc)
            if cancel:
                if self.worker is not None:
                    try:
                        self.worker.finish(cancel=True)
                    except Exception as exc:
                        self._cleanup_error("ワーカーの中止要求", exc)

    def _cleanup_error(self, location, exc):
        logging.getLogger(__name__).exception("%s に失敗しました", location)
        message = f"{location}: {exc or type(exc).__name__}"
        self.error = f"{self.error}; {message}" if self.error else message

    def close(self):
        self.stop(cancel=True)
        if self.thread is not None:
            self.thread.join()

    def _run(self, model_loader, language, device, settings):
        source = self.source
        microphone = isinstance(source, MicrophoneSource)
        bypass = microphone and source.bypass is not None
        pipeline = None
        engine = None
        source_started = False
        last_dsp_settings = None

        def prepare(samplerate, channels):
            nonlocal pipeline
            if not bypass:
                pipeline = BypassPipeline(samplerate, channels, settings)
                pipeline.start()
                self.meter_pipeline = pipeline
            worker = self.worker_factory(
                lambda: engine,
                samplerate,
                language,
                on_result=self._append,
                **({"diagnostics": self.diagnostics} if self.diagnostics else {}),
            )
            worker.start()
            self.worker = worker

        def frame_received(frame):
            nonlocal last_dsp_settings
            if self._stop.is_set():
                return
            if self.worker is None:
                prepare(frame.samplerate, frame.channels)
            started = perf_counter()
            samples = (
                pipeline.process_frame(frame.samples) if pipeline else frame.samples
            )
            if self.diagnostics:
                diag = self.diagnostics
                current_settings = frame.dsp_settings if bypass else settings
                if current_settings is not last_dsp_settings:
                    diag.emit(
                        "dsp_settings",
                        position=frame.position,
                        settings=current_settings,
                        initial_state="shared_stream_state_not_serialized"
                        if bypass and last_dsp_settings is None
                        else "fresh_or_updated",
                    )
                    last_dsp_settings = current_settings
                diag.audio(
                    "raw",
                    frame.raw if frame.raw is not None else frame.samples,
                    frame.samplerate,
                    frame.position,
                )
                diag.audio("processed", samples, frame.samplerate, frame.position)
                diag.emit(
                    "source",
                    position=frame.position,
                    samples=len(samples),
                    samplerate=frame.samplerate,
                    channels=frame.channels,
                    status=frame.status,
                    adc_time=frame.adc_time,
                    processing_ms=frame.processing_ms
                    if pipeline is None
                    else (perf_counter() - started) * 1000,
                )
            self.worker.submit(
                samples, wait=not microphone, stop=self._stop, position=frame.position
            )

        def source_finished(reason, error):
            if self.worker:
                self.worker.flush_reason = reason
            if self.diagnostics:
                self.diagnostics.emit(
                    "source_finished",
                    reason=reason,
                    error=str(error) if error else None,
                )
            if reason == "error":
                self.error = str(error) or "音声入力に失敗しました"
                logging.getLogger(__name__).error(
                    "音声入力に失敗しました: %s", self.error
                )
            self._source_done.set()

        try:
            path = model_loader()
            if self._stop.is_set():
                return
            engine = self.engine_factory(path, device)
            if self._stop.is_set():
                return
            if microphone:
                source.prepare()
                prepare(source.samplerate, source.channels)
            if self._stop.is_set():
                return
            self.state = "listening"
            source.start(frame_received, source_finished)
            source_started = True
            while not self._source_done.wait(0.05):
                if self._stop.is_set() or (
                    self.worker is not None and self.worker.error
                ):
                    break
        except Exception as exc:
            self.error = str(exc) or "文字起こしの初期化に失敗しました"
            logging.getLogger(__name__).exception("文字起こしの実行に失敗しました")
        finally:
            if source_started:
                try:
                    source.stop()
                except Exception as exc:
                    self._cleanup_error("音声入力の終了", exc)
            self.meter_pipeline = None
            if pipeline is not None:
                try:
                    pipeline.stop()
                except Exception as exc:
                    self._cleanup_error("DSP の終了", exc)
            if self.worker is not None:
                self.state = "draining"
                try:
                    self.worker.stop(cancel=self._cancel.is_set())
                except Exception as exc:
                    self._cleanup_error("ワーカーの終了", exc)
                self.error = self.error or self.worker.error
            elif engine is not None:
                try:
                    engine.close()
                except Exception as exc:
                    self._cleanup_error("エンジンの終了", exc)
            if self.on_subtitle:
                self.on_subtitle("")
            self.state = (
                "error"
                if self.error
                else "cancelled"
                if self._cancel.is_set()
                else "stopped"
            )
            if self.diagnostics:
                try:
                    self.diagnostics.close(
                        self.state,
                        recognition_error=self.error,
                        input_dropped=self.worker.dropped if self.worker else 0,
                    )
                except Exception as exc:
                    self._cleanup_error("診断セッションの終了", exc)
                    self.state = "error"

    def clear(self):
        with self._result_lock:
            self._results.clear()
            self._evicted = 0
            self._first_id = self._next_id

    def _append(self, segment):
        if self.diagnostics:
            self.diagnostics.emit("result", segment=asdict(segment))
        with self._result_lock:
            if len(self._results) == self._results.maxlen:
                self._evicted += 1
            self._results.append((self._next_id, segment))
            self._next_id += 1
            if self.on_subtitle and not self._stop.is_set():
                self.on_subtitle(segment.text)

    def status(self, after):
        worker = self.worker
        state = self.state
        if self.active:
            if self._cancel.is_set():
                state = "cancelling"
            elif self._stop.is_set():
                state = "draining"
            elif worker is not None and state == "listening":
                state = worker.state
        with self._result_lock:
            items = []
            for number, segment in reversed(self._results):
                if number <= after or len(items) == 200:
                    break
                items.append((number, segment))
            minimum = self._first_id + self._evicted
            evicted = self._evicted
        return dict(
            recording_path=str(self.diagnostics.path) if self.diagnostics else None,
            recording_error=self.diagnostics.error if self.diagnostics else None,
            recording_dropped=self.diagnostics.dropped if self.diagnostics else 0,
            state=state,
            active=self.active,
            error=self.error,
            dropped=worker.dropped if worker else 0,
            queue_peak=worker.queue_peak if worker else 0,
            queue_wait_ms=round(worker.queue_wait_ms, 1) if worker else 0.0,
            evicted=evicted,
            minimum=minimum,
            segments=[
                dict(id=number, **asdict(segment))
                for number, segment in reversed(items)
            ],
        )

    def transcript(self, format, timestamps=False):
        with self._result_lock:
            results = [segment for _, segment in self._results]
        if format == "txt":
            return "".join(
                (f"[{timestamp(s.start)} - {timestamp(s.end)}] " if timestamps else "")
                + f"{s.text}\n"
                for s in results
            )
        if format == "json":
            return (
                json.dumps([asdict(s) for s in results], indent=2, ensure_ascii=False)
                + "\n"
            )
        if format == "srt":
            return "\n".join(
                f"{i}\n{_srt_time(s.start)} --> {_srt_time(s.end)}\n{s.text}\n"
                for i, s in enumerate(results, 1)
            )
        raise ValueError("未対応の保存形式です")


def _srt_time(seconds):
    seconds, milliseconds = divmod(round(seconds * 1000), 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{milliseconds:03}"
