# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import logging
import os
import shutil
import subprocess
import sys
import threading
import uuid
import wave
from pathlib import Path
from time import monotonic

import numpy as np

from .audio import device as audio_device
from .paths import application_directory


def ffmpeg_executable():
    exe = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"

    bundled = getattr(sys, "_MEIPASS", None)
    directories = [application_directory()]
    if bundled:
        directories.insert(0, Path(bundled))
    else:
        directories.append(application_directory() / "build" / "ffmpeg" / "bin")
    for directory in directories:
        if (directory / exe).is_file():
            return str(directory / exe)
    return shutil.which(exe) or exe


class RecorderSink:
    """Object-style sink that writes incoming float32 frames to a temporary WAV
    and converts to MP3 in a background thread when stopped.

    This class is intended to be registered with `SinkManager.register(RecorderSinkInstance)`
    so that the SinkManager worker will call `consume(frames, meta)`.
    """

    def __init__(self, target_path: str, samplerate: int = 44100, channels: int = 1):
        self.target_path = str(target_path)
        if not self.target_path.lower().endswith(".mp3"):
            base = os.path.splitext(self.target_path)[0]
            self._out_path = base + ".mp3"
        else:
            self._out_path = self.target_path

        tmp_name = f".pymic_rec_{uuid.uuid4().hex}.wav"
        self._tmp_path = os.path.join(os.path.dirname(self._out_path) or ".", tmp_name)

        self._samplerate = int(samplerate or 44100)
        self._channels = int(channels or 1)

        # open wave file for writing; keep handle until stop()
        self._wf = wave.open(self._tmp_path, "wb")
        self._wf.setnchannels(self._channels)
        self._wf.setsampwidth(2)
        self._wf.setframerate(self._samplerate)

        self._closed = False
        self._conversion_thread = None
        self.conversion_error = None

    def consume(self, frames, meta=None):
        if frames is None or self._closed:
            return
        arr = np.asarray(frames, dtype=np.float32)
        if arr.size:
            int16 = (np.clip(arr, -1.0, 1.0) * 32767.0).astype(np.int16)
            self._wf.writeframes(int16.tobytes())

    def stop(self):
        # close wav and start conversion thread
        try:
            if not self._closed:
                self._wf.close()
                self._closed = True

            if self.target_path.lower().endswith(".wav"):
                os.replace(self._tmp_path, self.target_path)
                return {"ok": True, "path": self.target_path, "converting": False}

            def _convert_and_cleanup(tmp_path, out_path):
                temporary_output = f"{tmp_path}.mp3"
                try:
                    cmd = [
                        ffmpeg_executable(),
                        "-nostdin",
                        "-y",
                        "-i",
                        tmp_path,
                        "-codec:a",
                        "libmp3lame",
                        "-qscale:a",
                        "2",
                        temporary_output,
                    ]
                    proc = subprocess.run(
                        cmd,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.PIPE,
                        timeout=600,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    if proc.returncode != 0:
                        raise RuntimeError(
                            proc.stderr.decode(errors="replace").strip()[-300:]
                        )
                    if not os.path.getsize(temporary_output):
                        raise RuntimeError("出力ファイルが空です")
                    os.replace(temporary_output, out_path)
                    os.remove(tmp_path)
                except Exception as exc:
                    self.conversion_error = (
                        f"MP3 変換に失敗しました。元の WAV: {tmp_path} ({exc})"
                    )
                    logging.exception(
                        "MP3 conversion failed; WAV retained: %s", tmp_path
                    )
                finally:
                    try:
                        Path(temporary_output).unlink(missing_ok=True)
                    except OSError:
                        logging.exception("Could not remove temporary MP3")

            th = threading.Thread(
                target=_convert_and_cleanup,
                args=(self._tmp_path, self._out_path),
                daemon=False,
            )
            self._conversion_thread = th
            th.start()
            return {
                "ok": True,
                "path": str(self._out_path),
                "wav_path": self._tmp_path,
                "converting": True,
            }
        except Exception as e:
            return {"error": str(e)}


class Recorder:
    """Compatibility wrapper used by `Api`. Creates and registers a `RecorderSink` with
    the provided `SinkManager` and forwards `start`/`stop` calls.
    """

    def __init__(self, sink_mgr):
        self.sink_mgr = sink_mgr
        self._sid = None
        self._started_at = None
        self._elapsed_seconds = 0.0
        self._sink_obj = None
        self._stream = None
        self.last_input_rms = 0.0
        self._conversion = None
        self._error = None
        self._input_overflows = 0
        self._callback_error = None

    def is_recording(self):
        return self._sid is not None

    def elapsed_seconds(self):
        if self._started_at is not None:
            return monotonic() - self._started_at
        return self._elapsed_seconds

    def status(self):
        conversion = self._conversion
        return {
            "converting": bool(conversion and conversion._conversion_thread.is_alive()),
            "record_error": (conversion.conversion_error if conversion else None)
            or self._error,
        }

    def check_stream(self):
        stream = self._stream
        if stream is None:
            return
        try:
            if stream.active:
                return
        except Exception:
            logging.exception("Could not read recording stream state")
        result = self.stop()
        self._error = (
            "マイク入力が停止しました。音声デバイスを確認して録音を再開してください。"
        )
        if result.get("error"):
            self._error += f" ({result['error']})"

    def close(self):
        if self.is_recording():
            result = self.stop(timeout=None)
            if result.get("error"):
                logging.error(
                    "Could not finalize recording during shutdown: %s", result["error"]
                )
        if self._conversion is not None:
            self._conversion._conversion_thread.join()

    def start(self, target_path: str, samplerate: int, channels: int, device=None):
        if self.is_recording():
            return {"error": "already recording"}
        if not target_path:
            return {"error": "no target path"}
        if self.status()["converting"]:
            return {"error": "MP3 変換の完了を待ってください"}
        self._error = self._conversion = None
        self._input_overflows = 0
        self._callback_error = None
        try:
            rs = RecorderSink(target_path, samplerate=samplerate, channels=channels)
            resp = self.sink_mgr.register(rs, broadcast=False, maxsize=256)
            if resp.get("error") or not resp.get("id"):
                rs._wf.close()
                rs._closed = True
                return {
                    "error": "failed to register recorder sink",
                    "wav_path": rs._tmp_path,
                }
            self._sid = resp.get("id")
            self._sink_obj = rs
            # create and start dedicated input stream that dispatches frames to sinks
            try:

                def _callback(indata, frames, time, status):
                    self._input_overflows += bool(
                        getattr(status, "input_overflow", False)
                    )
                    try:
                        self.last_input_rms = float(
                            np.sqrt(np.mean(np.square(indata, dtype=np.float64)))
                        )
                        self.sink_mgr.dispatch(indata, sid=self._sid)
                    except Exception as exc:
                        self._callback_error = str(exc)

                with audio_device.input_thread():
                    self._stream = audio_device.create_input_stream(
                        device=device,
                        samplerate=samplerate,
                        channels=channels,
                        dtype="float32",
                        callback=_callback,
                    )
                    self._stream.start()
                    self._started_at = monotonic()
                    self._elapsed_seconds = 0.0
            except Exception as exc:
                if self._stream is not None:
                    try:
                        self._stream.close()
                    except Exception:
                        logging.exception("Failed to close input stream")
                self._stream = None
                self.sink_mgr.unregister(self._sid)
                rs._wf.close()
                rs._closed = True
                self._sid = self._sink_obj = None
                return {
                    "error": f"failed to start input stream: {exc}",
                    "wav_path": rs._tmp_path,
                }

            logging.getLogger(__name__).info(
                "Recorder started target=%s samplerate=%s channels=%s",
                target_path,
                samplerate,
                channels,
            )
            return {"ok": True}
        except Exception as e:
            return {"error": str(e)}

    def stop(self, *, timeout=5):
        if not self.is_recording():
            return {"error": "not recording"}
        try:
            logging.getLogger(__name__).info("Recorder stopping")
            # stop dedicated input stream if present
            stream, self._stream = self._stream, None
            self._elapsed_seconds = self.elapsed_seconds()
            self._started_at = None
            stream_error = None
            if stream is not None:
                for operation in (stream.stop, stream.close):
                    try:
                        operation()
                    except Exception as exc:
                        logging.exception("Could not release recording stream")
                        stream_error = str(exc)

            sid, sink_obj = self._sid, self._sink_obj
            result = self.sink_mgr.unregister(sid, timeout=timeout)
            if result.get("error"):
                return result
            self._sid = self._sink_obj = None
            result_stop = sink_obj.stop()
            result_stop["record_elapsed_seconds"] = self._elapsed_seconds
            if result_stop.get("converting"):
                self._conversion = sink_obj
            result_stop["metrics"] = result.get("metrics", {})
            result_stop["metrics"]["input_overflow"] = self._input_overflows
            if (
                self._input_overflows
                or result_stop["metrics"].get("dropped")
                or result_stop["metrics"].get("errors")
            ):
                result_stop["warning"] = "録音の一部が欠落したか書き込めませんでした"
            if self._callback_error or stream_error:
                result_stop["warning"] = self._callback_error or stream_error
            self._error = result_stop.get("error") or result_stop.get("warning")
            return result_stop
        except Exception as e:
            return {"error": str(e)}
