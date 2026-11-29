"""Application lifecycle for a single local transcription session."""

from collections import deque
from dataclasses import asdict
import json
import threading

from .audio_sources import MicrophoneSource
from .pipeline import BypassPipeline
from .transcription import FasterWhisperEngine, TranscriptionWorker


class TranscriptionSession:
    def __init__(
        self, engine_factory=FasterWhisperEngine, worker_factory=TranscriptionWorker
    ):
        self.engine_factory = engine_factory
        self.worker_factory = worker_factory
        self.source = None
        self.worker = None
        self.thread = None
        self.state = "idle"
        self.error = None
        self._stop = threading.Event()
        self._cancel = threading.Event()
        self._source_done = threading.Event()
        self._result_lock = threading.Lock()
        self._results = deque(maxlen=10000)
        self._next_id = 1
        self._first_id = 1
        self._evicted = 0

    @property
    def active(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, source, model_loader, language, device, settings):
        if self.active:
            raise ValueError("現在の文字起こしが終了するまでお待ちください")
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
            self._stop.set()
            self.source.request_stop()
            if cancel:
                self._cancel.set()
                if self.worker is not None:
                    self.worker.finish(cancel=True)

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

        def prepare(samplerate, channels):
            nonlocal pipeline
            if not bypass:
                pipeline = BypassPipeline(samplerate, channels, settings)
                pipeline.start()
            worker = self.worker_factory(
                lambda: engine, samplerate, language, on_result=self._append
            )
            worker.start()
            self.worker = worker

        def frame_received(frame):
            if self._stop.is_set():
                return
            if self.worker is None:
                prepare(frame.samplerate, frame.channels)
            samples = (
                pipeline.process_frame(frame.samples) if pipeline else frame.samples
            )
            self.worker.submit(
                samples, wait=not microphone, stop=self._stop, position=frame.position
            )

        def source_finished(reason, error):
            if reason == "error":
                self.error = str(error) or "音声入力に失敗しました"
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
        finally:
            if source_started:
                source.stop()
            if pipeline is not None:
                pipeline.stop()
            if self.worker is not None:
                self.state = "draining"
                self.worker.stop(cancel=self._cancel.is_set())
                self.error = self.error or self.worker.error
            elif engine is not None:
                try:
                    engine.close()
                except Exception as exc:
                    self.error = str(exc)
            self.state = (
                "error"
                if self.error
                else "cancelled"
                if self._cancel.is_set()
                else "stopped"
            )

    def clear(self):
        with self._result_lock:
            self._results.clear()
            self._evicted = 0
            self._first_id = self._next_id

    def _append(self, segment):
        with self._result_lock:
            if len(self._results) == self._results.maxlen:
                self._evicted += 1
            self._results.append((self._next_id, segment))
            self._next_id += 1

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

    def transcript(self, format):
        with self._result_lock:
            results = [segment for _, segment in self._results]
        if format == "txt":
            return "".join(f"{s.text}\n" for s in results)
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
