import traceback
import logging

import numpy as np

from . import audio_device
from .audio_sources import AudioFrame
from .pipeline import BypassPipeline


class BypassController:
    """Manages the input->pipeline->output stream and related lifecycle.

    This encapsulates the callback, pipeline creation, scaling, and sink
    dispatch so `Api` can delegate start/stop responsibilities.
    """

    def __init__(self, sink_mgr, collect_settings_callable):
        self.sink_mgr = sink_mgr
        self.collect_settings = collect_settings_callable
        self.stream = None
        self._pipeline = None
        self._current_samplerate = None
        self.last_input_rms = 0.0
        self.last_output_rms = 0.0
        self._source_listener = None
        # debug logging removed for production
        self._logger = logging.getLogger(__name__)

    def is_running(self):
        return self.stream is not None

    @property
    def samplerate(self):
        return self._current_samplerate

    def start(self, selected_input, selected_output):
        self._logger.debug(
            "[Bypass] start() called sel_in=%s sel_out=%s",
            selected_input,
            selected_output,
        )

        if not audio_device.is_available():
            self._logger.error("sounddevice library not available")
            return {"error": "sounddevice not available"}

        if self.stream is not None:
            return {"error": "already running"}

        if selected_input is None or selected_output is None:
            return {"error": "input or output device not selected"}

        try:
            in_dev = audio_device.query_device(selected_input)
            out_dev = audio_device.query_device(selected_output)

            samplerate = int(
                in_dev.get("default_samplerate")
                or out_dev.get("default_samplerate")
                or 44100
            )
            in_channels = int(in_dev.get("max_input_channels") or 1)
            out_channels = int(out_dev.get("max_output_channels") or 1)
            channels = max(in_channels, out_channels)

            settings_snapshot = self.collect_settings()
            self._pipeline = BypassPipeline(
                samplerate=samplerate, channels=channels, settings=settings_snapshot
            )
            try:
                self._pipeline.start()
            except Exception:
                self._logger.exception("Failed to start pipeline")

            # remember samplerate for sinks (VAD/transcribe)
            self._current_samplerate = samplerate

            # Ensure selected input/output are compatible (same host API). If not,
            # attempt to pick a compatible pair from available hostapis.
            try:
                devs = audio_device.query_devices()
                hostapis = audio_device.query_hostapis()
                compatible = False
                for h in hostapis or []:
                    h_devs = h.get("devices") or []
                    if (
                        isinstance(h_devs, (list, tuple))
                        and selected_input in h_devs
                        and selected_output in h_devs
                    ):
                        compatible = True
                        break
                if not compatible:
                    # find a hostapi that has at least one input and one output device
                    picked_in = None
                    picked_out = None
                    for h in hostapis or []:
                        for idx in h.get("devices") or []:
                            try:
                                d = devs[int(idx)]
                            except Exception:
                                continue
                            if picked_in is None and d.get("max_input_channels", 0) > 0:
                                picked_in = int(idx)
                            if (
                                picked_out is None
                                and d.get("max_output_channels", 0) > 0
                            ):
                                picked_out = int(idx)
                            if picked_in is not None and picked_out is not None:
                                break
                        if picked_in is not None and picked_out is not None:
                            break
                    if picked_in is not None and picked_out is not None:
                        # override selection with compatible pair
                        try:
                            selected_input = picked_in
                            selected_output = picked_out
                        except Exception:
                            pass
                    else:
                        # leave selections as-is; let create_stream raise a clear error
                        pass
            except Exception:
                pass

            def _scale_buffer(buf, target_dtype):
                if np.issubdtype(buf.dtype, np.integer) or np.issubdtype(
                    target_dtype, np.integer
                ):
                    tgt_info = (
                        np.iinfo(target_dtype)
                        if np.issubdtype(target_dtype, np.integer)
                        else np.iinfo(buf.dtype)
                    )
                    denom = float(max(abs(tgt_info.min), abs(tgt_info.max)))
                    f = buf.astype(np.float32) / denom
                    f = np.clip(f, -1.0, 1.0 - (1.0 / denom))
                    return np.rint(f * denom).astype(target_dtype)
                else:
                    f = buf.astype(np.float32)
                    f = np.clip(f, -1.0, 1.0)
                    return f.astype(target_dtype)

            position = 0
            active_listener = None
            listener_start = 0

            def callback(indata, outdata, frames, time, status):
                nonlocal position, active_listener, listener_start
                if status:
                    self._logger.warning("Stream callback status: %s", status)
                try:
                    # normalize input
                    if np.issubdtype(indata.dtype, np.integer):
                        info = np.iinfo(indata.dtype)
                        denom = float(max(abs(info.min), abs(info.max)))
                        fdata = indata.astype(np.float32) / denom
                    else:
                        fdata = indata.astype(np.float32)

                    fdata = np.asarray(fdata)
                    if fdata.ndim == 1:
                        fdata = fdata.reshape(-1, 1)

                    # update input level
                    try:
                        self.last_input_rms = float(
                            np.sqrt(np.mean(np.square(fdata.astype(np.float64))))
                        )
                    except Exception:
                        pass

                    # process via pipeline
                    try:
                        if self._pipeline is not None:
                            out_frames = self._pipeline.process_frame(fdata)
                        else:
                            out_frames = fdata
                    except Exception:
                        out_frames = fdata

                    # update output level from pipeline if available
                    try:
                        if self._pipeline is not None:
                            lv = self._pipeline.get_levels()
                            self.last_input_rms = float(
                                lv.get("input_rms", self.last_input_rms)
                            )
                            self.last_output_rms = float(
                                lv.get("output_rms", self.last_output_rms)
                            )
                    except Exception:
                        try:
                            self.last_output_rms = float(
                                np.sqrt(
                                    np.mean(np.square(out_frames.astype(np.float64)))
                                )
                            )
                        except Exception:
                            pass

                    # levels updated; no debug logging

                    # dispatch to sinks (non-blocking)
                    try:
                        if out_frames.size > 0:
                            self.sink_mgr.dispatch(out_frames)
                    except Exception:
                        self._logger.exception("Error dispatching to sinks")

                    # write to outdata with simple scaling
                    try:
                        if out_frames.shape[1] == 1 and outdata.shape[1] > 1:
                            out_ch_dtype = outdata.dtype
                            outdata[:, 0] = _scale_buffer(
                                out_frames[:, 0], out_ch_dtype
                            )
                            if outdata.shape[1] > 1:
                                outdata[:, 1:] = 0
                        else:
                            nch = min(out_frames.shape[1], outdata.shape[1])
                            for ch in range(nch):
                                out_ch_dtype = outdata.dtype
                                outdata[:, ch] = _scale_buffer(
                                    out_frames[:, ch], out_ch_dtype
                                )
                            if outdata.shape[1] > nch:
                                outdata[:, nch:] = 0
                    except Exception:
                        outdata.fill(0)
                    listener = self._source_listener
                    if listener is not active_listener:
                        active_listener, listener_start = listener, position
                    if listener is not None:
                        try:
                            listener[0](
                                AudioFrame(
                                    out_frames, samplerate, position - listener_start
                                )
                            )
                        except Exception:
                            self._logger.exception("ASR frame submission failed")
                    position += frames
                except Exception:
                    outdata.fill(0)

            self.stream = audio_device.create_stream(
                device=(selected_input, selected_output),
                samplerate=samplerate,
                channels=channels,
                callback=callback,
            )
            self.stream.start()
            return {"running": True}
        except Exception as e:
            if self.stream is not None:
                try:
                    self.stream.close()
                except Exception:
                    self._logger.exception("Failed to close stream after start failure")
            self.stream = None
            self._current_samplerate = None
            if self._pipeline is not None:
                self._pipeline.stop()
                self._pipeline = None
            self._logger.exception("Bypass start() exception: %s", str(e))
            return {"error": str(e), "trace": traceback.format_exc()}

    def stop(self):
        if self.stream is None:
            return {"error": "not running"}
        try:
            try:
                self.stream.stop()
            except Exception:
                pass
            try:
                self.stream.close()
            except Exception:
                pass
            self.stream = None

            # stop pipeline if present
            try:
                if self._pipeline is not None:
                    try:
                        self._pipeline.stop()
                    except Exception:
                        pass
            except Exception:
                pass
            finally:
                self._pipeline = None

            # clear measured levels when bypass stops
            try:
                self.last_input_rms = 0.0
            except Exception:
                pass
            try:
                self.last_output_rms = 0.0
            except Exception:
                pass
            try:
                self._current_samplerate = None
            except Exception:
                pass

            return {"running": False}
        except Exception as e:
            return {"error": str(e), "trace": traceback.format_exc()}

    def attach_source(self, callback):
        if not self.is_running():
            raise RuntimeError("バイパスが停止しています")
        self._source_listener = (callback, None)

    def detach_source(self):
        self._source_listener = None

    def get_levels(self):
        try:
            if self._pipeline is not None:
                return self._pipeline.get_levels()
        except Exception:
            pass
        return {
            "input_rms": float(self.last_input_rms or 0.0),
            "output_rms": float(self.last_output_rms or 0.0),
        }

    def apply_settings(self, settings_snapshot: dict):
        """Apply settings snapshot to the active pipeline if present."""
        try:
            if self._pipeline is not None:
                try:
                    self._pipeline.apply_settings(settings_snapshot or {})
                    return {"ok": True}
                except Exception as e:
                    return {"error": str(e)}
            return {"error": "no pipeline"}
        except Exception as e:
            return {"error": str(e)}
