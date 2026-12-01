# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Duplex stream, block processing, output routing and bounded diagnostics."""

from collections import deque
from time import perf_counter_ns
import logging

import numpy as np

from . import device as audio_device
from .sources import AudioFrame
from .pipeline import BypassPipeline
from ..config.settings import DEFAULT_SETTINGS
from ..dsp.voice import VoiceRoute


logger = logging.getLogger(__name__)


class CallbackMetrics:
    flags = ("input_underflow", "input_overflow", "output_underflow", "output_overflow")

    def __init__(self):
        self.samples = deque(maxlen=4096)
        self.count = self.max_ns = self.over_deadline = 0
        self.status = dict.fromkeys(self.flags, 0)

    def record(self, elapsed, deadline, status):
        self.count += 1
        self.max_ns = max(self.max_ns, elapsed)
        self.over_deadline += elapsed > deadline
        self.samples.append(elapsed)
        if status:
            for flag in self.flags:
                self.status[flag] += bool(getattr(status, flag, False))

    def snapshot(self):
        samples = self.samples.copy()
        median, p99 = np.percentile(samples, [50, 99]) / 1e6 if samples else (0.0, 0.0)
        return dict(
            callbacks=self.count,
            median_ms=float(median),
            p99_ms=float(p99),
            max_ms=self.max_ns / 1e6,
            over_deadline=self.over_deadline,
            **self.status,
        )


class BypassController:
    def __init__(self, sink_mgr, collect_settings):
        self.sink_mgr = sink_mgr
        self.collect_settings = collect_settings
        self.voice = VoiceRoute(DEFAULT_SETTINGS["voice"])
        self.stream = None
        self._pipeline = None
        self._current_samplerate = None
        self._source_listener = None
        self.muted = False
        self.error = None
        self.metrics = CallbackMetrics()

    def is_running(self):
        return self.stream is not None

    def check_stream(self):
        if self.stream is None:
            return True
        try:
            active = self.stream.active
        except Exception as exc:
            logger.warning("Could not read duplex stream state: %s", exc)
            active = False
        if not active:
            self.error = (
                "音声ストリームが停止しました。音声デバイスを確認して再開してください。"
            )
        return active

    @property
    def samplerate(self):
        return self._current_samplerate

    def start(self, selected_input, selected_output):
        if self.is_running():
            return {"error": "already running"}
        if not audio_device.is_available():
            return {"error": "sounddevice not available"}
        if (
            selected_input is None
            or selected_output is None
            or min(selected_input, selected_output) < 0
        ):
            return {"error": "音声の入力・出力デバイスを選択してください"}

        self.error = None
        try:
            with audio_device.input_thread():
                self._open(selected_input, selected_output)
            return {"running": True}
        except Exception as exc:
            if self.stream is not None:
                self.stop()
            elif self._pipeline is not None:
                self._pipeline.stop()
                self._pipeline = None
                self._current_samplerate = None
            self.voice.stop()
            self.error = str(exc)
            logger.exception("Could not start duplex stream")
            return {"error": self.error}

    def _open(self, selected_input, selected_output):
        input_device = audio_device.query_device(selected_input)
        output_device = audio_device.query_device(selected_output)
        if input_device.get("hostapi") != output_device.get("hostapi"):
            raise ValueError("入力と出力に同じホスト API のデバイスを選んでください")
        samplerate = int(input_device["default_samplerate"])
        input_channels = int(input_device["max_input_channels"])
        output_channels = int(output_device["max_output_channels"])
        if min(input_channels, output_channels) < 1:
            raise ValueError("入力または出力に対応していないデバイスです")
        pipeline = BypassPipeline(samplerate, input_channels, self.collect_settings())
        pipeline.start()
        self.voice.start(samplerate, input_channels)
        self._pipeline = pipeline
        self._current_samplerate = samplerate
        metrics = self.metrics = CallbackMetrics()
        position = listener_start = 0
        active_listener = None

        def callback(indata, outdata, frames, time_info, status):
            nonlocal position, active_listener, listener_start
            start = perf_counter_ns()
            try:
                processed = pipeline.process_frame(indata)
                output = processed if pipeline.adjustments_enabled else indata
                output = self.voice.process(output)
                if self.muted:
                    outdata.fill(0)
                elif input_channels == 1:
                    outdata[:] = output
                else:
                    common = min(input_channels, output_channels)
                    outdata[:, :common] = output[:, :common]
                    outdata[:, common:] = 0
                self.sink_mgr.dispatch(processed)
                listener = self._source_listener
                if listener is not active_listener:
                    active_listener, listener_start = listener, position
                if listener is not None:
                    listener(
                        AudioFrame(
                            processed,
                            samplerate,
                            position - listener_start,
                            raw=indata,
                            dsp_settings=pipeline.settings,
                            adc_time=getattr(time_info, "inputBufferAdcTime", None),
                            status={
                                key: bool(getattr(status, key, False))
                                for key in metrics.flags
                            },
                            processing_ms=(perf_counter_ns() - start) / 1e6,
                        )
                    )
            except Exception as exc:
                outdata.fill(0)
                self.error = f"音声処理エラー: {exc}"
            finally:
                position += frames
                metrics.record(
                    perf_counter_ns() - start, frames * 1e9 / samplerate, status
                )

        self.stream = audio_device.create_stream(
            device=(selected_input, selected_output),
            samplerate=samplerate,
            channels=(input_channels, output_channels),
            callback=callback,
        )
        self.stream.start()

    def stop(self):
        if self.stream is None:
            return {"error": "not running"}
        errors = []
        stream, self.stream = self.stream, None
        try:
            with audio_device.input_thread():
                for operation in (stream.stop, stream.close):
                    try:
                        operation()
                    except Exception as exc:
                        errors.append(str(exc))
                        logger.exception("Could not release duplex stream")
        except OSError as exc:
            errors.append(str(exc))
            try:
                stream.close()
            except Exception:
                logger.exception("Could not close duplex stream")
        finally:
            self.voice.stop()
            self.detach_source()
            if self._pipeline is not None:
                self._pipeline.stop()
                self._pipeline = None
            self._current_samplerate = None
        if errors:
            self.error = self.error or " / ".join(errors)
            return {"running": False, "error": self.error}
        return {"running": False}

    def attach_source(self, callback):
        if not self.is_running():
            raise RuntimeError("バイパスが停止しています")
        self._source_listener = callback

    def detach_source(self):
        self._source_listener = None

    def get_levels(self):
        pipeline = self._pipeline
        levels = (
            pipeline.get_levels() if pipeline else {"input_rms": 0.0, "output_rms": 0.0}
        )
        if self.muted:
            levels["output_rms"] = 0.0
        return levels

    def apply_settings(self, settings_snapshot):
        pipeline = self._pipeline
        if pipeline is None:
            return {"error": "no pipeline"}
        pipeline.apply_settings(settings_snapshot)
        return {"ok": True}
