# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import importlib
import logging
import math
import threading
import traceback
from contextlib import ExitStack
from pathlib import Path

from .audio import device as audio_device
from .audio.bypass import BypassController
from .audio.sinks import SinkManager
from .audio.sources import MicrophoneSource
from .config.presets import PresetManager, voice_settings

# numpy usage moved to pipeline/recorder/bypass_controller; avoid importing here
from .config.settings import SettingsManager
from .obs import Subtitles
from .recording import Recorder
from .session.controls import TranscriptionControls

_pedalboard_mod = importlib.import_module("pedalboard._pedalboard")
Pedalboard = getattr(_pedalboard_mod, "Pedalboard", None)
PBNoiseGate = getattr(_pedalboard_mod, "NoiseGate", None)
PBCompressor = getattr(_pedalboard_mod, "Compressor", None)
PBHighpassFilter = getattr(_pedalboard_mod, "HighpassFilter", None)

HAS_PEDALBOARD = all(
    x is not None for x in (Pedalboard, PBNoiseGate, PBCompressor, PBHighpassFilter)
)


class Api:
    def get_build_info(self):
        from .version import get_build_info

        return get_build_info()

    def get_about_info(self):
        from .about import about_info

        return about_info()

    def get_about_documents(self, document):
        from .about import about_documents

        return about_documents(document)

    def open_about_repository(self):
        from .about import open_repository

        return open_repository()

    """Audio bypass API: list/select devices and start/stop a direct input->output passthrough."""

    def __init__(self):
        # recording state (delegated to Recorder)
        self.selected_input = None
        self.selected_output = None
        self.stream = None
        self._record_stream = None
        # last-measured levels (RMS, linear)
        self.last_input_rms = 0.0
        self.last_output_rms = 0.0
        # sink manager (extracted to reduce Api size)
        self._sink_mgr = SinkManager()
        # recorder helper handles WAV writing and MP3 conversion
        self._recorder = Recorder(self._sink_mgr)
        # volume as linear multiplier (1.0 = unchanged)
        self.volume = 1.0
        # Noise gate settings
        self.gate_enabled = False
        self.gate_threshold_db = -40.0
        self.gate_attack_ms = 10.0
        self.gate_release_ms = 100.0
        # High-pass filter settings
        self.hpf_enabled = False
        self.hpf_cutoff_hz = 80.0
        # Noise reduction (noisereduce) settings
        self.nr_enabled = False
        self.nr_strength = 0.9
        # Compressor settings
        self.comp_enabled = False
        self.comp_threshold_db = -24.0
        self.comp_ratio = 4.0
        self.comp_attack_ms = 10.0
        self.comp_release_ms = 120.0
        self.comp_makeup_db = 0.0
        # Post-gain de-hiss (white noise suppression) settings
        self.dehiss_enabled = True
        self.dehiss_lpf_hz = 9000.0
        self.dehiss_threshold_db = -58.0
        self.dehiss_strength = 0.65
        self._transcription = TranscriptionControls()
        self._window = None
        self._desktop = None
        self._record_lock = threading.RLock()
        # Settings persistence
        self._settings_manager = SettingsManager()
        self._subtitles = Subtitles(
            self._settings_manager.settings_path.with_name("obs.json")
        )
        self._transcription.session.on_subtitle = self._subtitles.publish
        self._presets = PresetManager(self._settings_manager.settings_path)
        saved = self._settings_manager.load()
        self._load_recording_preferences(saved)

        self._logger = logging.getLogger(__name__)
        # current stream samplerate (set when bypass starts)
        self._current_samplerate = None
        # injected pipeline instance (BypassPipeline)
        self._pipeline = None
        # bypass controller handles stream and pipeline lifecycle
        self._bypass_controller = BypassController(
            self._sink_mgr, self._collect_pipeline_settings
        )

        try:
            initial = voice_settings(saved.get("voice", {}))
        except ValueError as exc:
            self._logger.warning("Invalid saved voice settings: %s", exc)
            initial = voice_settings({})
        self._apply_settings({**saved, "voice": {**initial, "enabled": False}})

        if saved.get("bypass_enabled") is True:
            result = self.start_bypass()
            if "error" in result:
                self._bypass_controller.error = result["error"]
                self._logger.warning(
                    "Saved bypass could not start: %s", result["error"]
                )

    # Settings persistence API (called from JavaScript)

    def save_settings(self):
        """Save current settings to the user data directory."""
        try:
            settings = self._collect_settings()
            settings["recording"] = self.recording_preferences()
            settings["bypass_enabled"] = self.is_running()["running"]
            self._settings_manager.save(settings)
            return {
                "ok": True,
                "path": str(self._settings_manager.settings_path),
            }
        except Exception as e:
            return {"error": str(e)}

    def load_settings(self):
        """Load settings from disk and apply them."""
        try:
            settings = self._settings_manager.load()
            self._apply_settings(settings)
            self._load_recording_preferences(settings)
            self._maybe_apply_pipeline_settings()
            return {"ok": True, "settings": settings}
        except Exception as e:
            return {"error": str(e)}

    def reset_settings(self):
        """Reset all settings to defaults and return them."""
        try:
            defaults = self._settings_manager.reset_defaults()
            self._apply_settings(defaults)
            self._load_recording_preferences(defaults)
            self._maybe_apply_pipeline_settings()
            return {"ok": True, "settings": defaults}
        except Exception as e:
            return {"error": str(e)}

    def get_settings_path(self):
        """Return the path where settings are stored."""
        return {"path": str(self._settings_manager.settings_path)}

    def get_easy_settings(self):
        try:
            return {
                "engine": "pedalboard" if Pedalboard is not None else "native",
                "nr": {
                    "enabled": bool(self.nr_enabled),
                    "strength": float(self.nr_strength),
                },
                "gate": {
                    "enabled": bool(self.gate_enabled),
                    "strength": float(self._get_gate_strength()),
                },
                "hpf": {
                    "enabled": bool(self.hpf_enabled),
                    "strength": float(self._get_hpf_strength()),
                },
                "compressor": {
                    "enabled": bool(self.comp_enabled),
                    "strength": float(self._get_comp_strength()),
                },
                "final_noise": {
                    "enabled": bool(self.dehiss_enabled),
                    "strength": float(self.dehiss_strength),
                },
            }
        except Exception as e:
            return {"error": str(e)}

    def _to_strength01(self, value):
        """
        Convert input to a float in the 0.0-1.0 range.
        Raises ValueError for non-numeric or out-of-range inputs.
        """
        try:
            s = float(value)
        except Exception:
            raise ValueError("strength must be a number")
        if s < 0.0 or s > 1.0:
            raise ValueError("strength must be between 0 and 1")
        return s

    def _get_gate_strength(self):
        try:
            s = (float(self.gate_threshold_db) + 70.0) / 45.0
            return max(0.0, min(1.0, s))
        except Exception:
            return 0.0

    def _get_hpf_strength(self):
        try:
            s = (float(self.hpf_cutoff_hz) - 50.0) / 150.0
            return max(0.0, min(1.0, s))
        except Exception:
            return 0.0

    def _get_comp_strength(self):
        try:
            s = (float(self.comp_ratio) - 2.0) / 6.0
            return max(0.0, min(1.0, s))
        except Exception:
            return 0.0

    def _collect_settings(self):
        return {
            **self._collect_pipeline_settings(),
            "voice": self._bypass_controller.voice.settings(),
        }

    def _collect_pipeline_settings(self):
        try:
            gain_db = 20.0 * math.log10(self.volume) if self.volume > 0 else 0.0
        except Exception:
            gain_db = 0.0
        return {
            "gain_db": float(gain_db),
            "input_device": self.selected_input,
            "output_device": self.selected_output,
            "gate": {
                "enabled": bool(self.gate_enabled),
                "threshold_db": float(self.gate_threshold_db),
                "attack_ms": float(self.gate_attack_ms),
                "release_ms": float(self.gate_release_ms),
            },
            "hpf": {
                "enabled": bool(self.hpf_enabled),
                "cutoff_hz": float(self.hpf_cutoff_hz),
            },
            "nr": {
                "enabled": bool(self.nr_enabled),
                "strength": float(self.nr_strength),
            },
            "compressor": {
                "enabled": bool(self.comp_enabled),
                "threshold_db": float(self.comp_threshold_db),
                "ratio": float(self.comp_ratio),
                "attack_ms": float(self.comp_attack_ms),
                "release_ms": float(self.comp_release_ms),
                "makeup_db": float(self.comp_makeup_db),
            },
            "dehiss": {
                "enabled": bool(self.dehiss_enabled),
                "strength": float(self.dehiss_strength),
                "threshold_db": float(self.dehiss_threshold_db),
                "lpf_hz": float(self.dehiss_lpf_hz),
            },
        }

    def voice(self, patch=None):
        with self._transcription.lock:
            route = self._bypass_controller.voice
            if patch is not None:
                try:
                    route.configure(voice_settings({**route.settings(), **patch}))
                except (TypeError, ValueError) as exc:
                    return {**route.status(), "error": str(exc)}
            return route.status()

    def _apply_settings(self, settings: dict):
        with self._transcription.lock:
            self._bypass_controller.voice.configure(
                voice_settings(settings.get("voice", {}))
            )
        try:
            try:
                if getattr(self, "_logger", None) is not None:
                    self._logger.info(
                        "Applying settings from load/reset: %s", str(settings)
                    )
            except Exception:
                pass
            if not isinstance(settings, dict):
                return
            if "gain_db" in settings:
                try:
                    g = float(settings.get("gain_db", 0.0))
                    self.volume = float(10.0 ** (g / 20.0))
                except Exception:
                    pass
            if "input_device" in settings:
                try:
                    self.selected_input = settings.get("input_device")
                except Exception:
                    pass
            if "output_device" in settings:
                try:
                    self.selected_output = settings.get("output_device")
                except Exception:
                    pass
            gate = settings.get("gate") or {}
            try:
                self.gate_enabled = bool(gate.get("enabled", self.gate_enabled))
                self.gate_threshold_db = float(
                    gate.get("threshold_db", self.gate_threshold_db)
                )
                self.gate_attack_ms = float(gate.get("attack_ms", self.gate_attack_ms))
                self.gate_release_ms = float(
                    gate.get("release_ms", self.gate_release_ms)
                )
            except Exception:
                pass

            hpf = settings.get("hpf") or {}
            try:
                self.hpf_enabled = bool(hpf.get("enabled", self.hpf_enabled))
                self.hpf_cutoff_hz = float(hpf.get("cutoff_hz", self.hpf_cutoff_hz))
            except Exception:
                pass

            nr = settings.get("nr") or {}
            try:
                self.nr_enabled = bool(nr.get("enabled", self.nr_enabled))
                self.nr_strength = float(nr.get("strength", self.nr_strength))
            except Exception:
                pass

            comp = settings.get("compressor") or {}
            try:
                self.comp_enabled = bool(comp.get("enabled", self.comp_enabled))
                self.comp_threshold_db = float(
                    comp.get("threshold_db", self.comp_threshold_db)
                )
                self.comp_ratio = float(comp.get("ratio", self.comp_ratio))
                self.comp_attack_ms = float(comp.get("attack_ms", self.comp_attack_ms))
                self.comp_release_ms = float(
                    comp.get("release_ms", self.comp_release_ms)
                )
                self.comp_makeup_db = float(comp.get("makeup_db", self.comp_makeup_db))
            except Exception:
                pass

            deh = settings.get("dehiss") or {}
            try:
                self.dehiss_enabled = bool(deh.get("enabled", self.dehiss_enabled))
                self.dehiss_strength = float(deh.get("strength", self.dehiss_strength))
                self.dehiss_threshold_db = float(
                    deh.get("threshold_db", self.dehiss_threshold_db)
                )
                self.dehiss_lpf_hz = float(deh.get("lpf_hz", self.dehiss_lpf_hz))
            except Exception:
                pass
        except Exception:
            pass

    def _maybe_apply_pipeline_settings(self):
        """If a pipeline exists, apply the current settings snapshot to it."""
        try:
            settings = self._collect_pipeline_settings()
            self._logger.info("Applying settings snapshot to pipeline")

            # First try Api-level pipeline (if present)
            pipeline = getattr(self, "_pipeline", None)
            if pipeline is not None:
                try:
                    pipeline.apply_settings(settings)
                except Exception:
                    self._logger.exception("Failed to apply settings to API pipeline")
            else:
                # If bypass controller manages the active pipeline, delegate to it
                bypass_controller = getattr(self, "_bypass_controller", None)
                if bypass_controller is not None:
                    try:
                        bypass_controller.apply_settings(settings)
                    except Exception:
                        self._logger.exception(
                            "Failed to apply settings to bypass controller"
                        )
        except Exception:
            pass

    def get_audio_devices(self):
        self._logger.info("API: get_audio_devices called")
        with self._transcription.lock:
            return audio_device.get_audio_devices()

    def refresh_audio_devices(self):
        with self._transcription.lock, self._record_lock:
            session = self._transcription.session
            if (
                self.is_running()["running"]
                or self._recorder.is_recording()
                or session.active
                and isinstance(session.source, MicrophoneSource)
            ):
                return {
                    "error": "バイパス、録音、マイク文字起こしを停止してから再取得してください"
                }
            devices = []
            for selected in (self.selected_input, self.selected_output):
                try:
                    devices.append(
                        audio_device.query_device(selected)["name"]
                        if selected is not None
                        else None
                    )
                except Exception:
                    devices.append(None)
            try:
                audio_device.refresh_devices()
            except Exception as exc:
                self._logger.exception("Could not refresh PortAudio devices")
                return {"error": str(exc)}
            response = audio_device.get_audio_devices()
            for attribute, name, direction in zip(
                ("selected_input", "selected_output"), devices, ("input", "output")
            ):
                candidates = [
                    item["index"]
                    for item in response.get("devices", [])
                    if item["name"] == name and item.get(f"max_{direction}_channels", 0)
                ]
                previous = getattr(self, attribute)
                setattr(
                    self,
                    attribute,
                    previous
                    if previous in candidates
                    else candidates[0]
                    if len(candidates) == 1
                    else None,
                )
            return response

    def get_audio_diagnostics(self):
        return {**self._bypass_controller.metrics.snapshot(), "voice": self.voice()}

    # --- Recording / Save dialog API ---
    def _load_recording_preferences(self, settings):
        saved = settings.get("recording")
        saved = saved if isinstance(saved, dict) else {}
        fmt, directory = saved.get("format"), saved.get("directory")
        self._recording_preferences = {
            "format": "mp3" if fmt == "mp3" else "wav",
            "directory": directory if isinstance(directory, str) else "",
        }

    def recording_preferences(self, action="status", value=None):
        try:
            if action == "format":
                if value not in ("wav", "mp3"):
                    raise ValueError("録音形式を選択してください")
                with self._record_lock:
                    self._recording_preferences = {
                        **self._recording_preferences,
                        "format": value,
                    }
            elif action in ("choose_directory", "reset_directory"):
                directory = ""
                if action == "choose_directory":
                    from webview import FileDialog

                    if self._window is None:
                        raise RuntimeError("保存先ダイアログを表示できません")
                    files = self._window.create_file_dialog(
                        FileDialog.FOLDER,
                        directory=self._recording_preferences["directory"],
                    )
                    if not files:
                        return dict(self._recording_preferences)
                    directory = files[0] if isinstance(files, (tuple, list)) else files
                with self._record_lock:
                    self._recording_preferences = {
                        **self._recording_preferences,
                        "directory": directory,
                    }
            elif action != "status":
                raise ValueError("未対応の操作です")
            return dict(self._recording_preferences)
        except Exception as exc:
            return {"error": str(exc)}

    def open_save_file_dialog(self):
        try:
            preferences = self.recording_preferences()
            fmt = preferences["format"]
            directory = preferences["directory"]
            formats = (fmt, "mp3" if fmt == "wav" else "wav")
            if self._window is not None:
                from webview import FileDialog

                files = self._window.create_file_dialog(
                    FileDialog.SAVE,
                    directory=directory,
                    save_filename=f"recording.{fmt}",
                    file_types=tuple(f"{ext.upper()} (*.{ext})" for ext in formats),
                )
                if not files:
                    return {"path": None}
                path = Path(files[0] if isinstance(files, (tuple, list)) else files)
                if path.suffix.lower() not in (".wav", ".mp3"):
                    path = path.with_name(f"{path.name}.{fmt}")
                return {"path": str(path)}
            # Use tkinter filedialog to show native save dialog
            import tkinter as tk
            from tkinter import filedialog

            root = tk.Tk()
            root.withdraw()
            try:
                # put dialog on top
                root.call("wm", "attributes", ".", "-topmost", True)
            except Exception:
                pass
            path = filedialog.asksaveasfilename(
                initialdir=directory,
                initialfile=f"recording.{fmt}",
                defaultextension=f".{fmt}",
                filetypes=[
                    *((f"{ext.upper()} files", f"*.{ext}") for ext in formats),
                    ("All files", "*.*"),
                ],
            )
            try:
                root.destroy()
            except Exception:
                pass
            if not path:
                return {"path": None}
            return {"path": str(path)}
        except Exception as e:
            return {"error": str(e)}

    def start_record(self, target_path: str):
        with self._record_lock:
            if self._transcription.closed:
                return {"error": "アプリを終了しています"}
            return self._start_record(target_path)

    def _start_record(self, target_path):
        """Begin recording from the selected input device and stream samples to
        a temporary WAV file in the same directory as `target_path`.
        The final MP3 will be produced when `stop_record` is called.
        """
        if not audio_device.is_available():
            return {"error": "sounddevice not available"}
        if self._recorder.is_recording() or self._record_stream is not None:
            return {"error": "already recording"}
        # Delegate recording to Recorder which manages stream and sinks
        try:
            input_device = self.selected_input
            if input_device is None:
                defaults = audio_device.get_default_device()
                input_device = defaults[0] if defaults else None
            if input_device is None or input_device < 0:
                return {"error": "入力マイクが見つかりません"}
            dev = audio_device.query_device(input_device)
            samplerate = int(dev.get("default_samplerate") or 44100)
            channels = int(dev.get("max_input_channels") or 1)
            self._logger.info(
                "API: start_record target=%s input=%s sr=%s ch=%s",
                str(target_path),
                str(input_device),
                samplerate,
                channels,
            )
            return self._recorder.start(
                target_path, samplerate, channels, device=input_device
            )
        except Exception as e:
            return {"error": str(e), "trace": traceback.format_exc()}

    def stop_record(self):
        with self._record_lock:
            return self._stop_record()

    def _stop_record(self):
        """Stop recording and convert the temporary WAV to the final file."""
        try:
            had_record_stream = self._record_stream is not None
            try:
                if self._record_stream is not None:
                    if hasattr(self._record_stream, "stop"):
                        try:
                            self._record_stream.stop()
                        except Exception:
                            pass
                    if hasattr(self._record_stream, "close"):
                        try:
                            self._record_stream.close()
                        except Exception:
                            pass
            except Exception:
                pass

            # clear reference to dedicated record stream
            self._record_stream = None

            # stop recorder (unregister sink, convert file)
            self._logger.info("API: stop_record called")
            try:
                resp = self._recorder.stop()
            except Exception as e:
                self._logger.exception("API: error stopping recorder")
                resp = {"error": str(e)}

            # clear input level if we stopped a dedicated input stream
            try:
                if had_record_stream:
                    self.last_input_rms = 0.0
            except Exception:
                pass

            return resp
        except Exception as e:
            return {"error": str(e), "trace": traceback.format_exc()}

    def set_input_device(self, index):
        try:
            idx = int(index)
            self.selected_input = idx
            self._logger.info("API: set_input_device %s", idx)
            return {"selected_input": idx}
        except Exception as e:
            return {"error": "invalid index", "detail": str(e)}

    def set_output_device(self, index):
        try:
            idx = int(index)
            self.selected_output = idx
            self._logger.info("API: set_output_device %s", idx)
            return {"selected_output": idx}
        except Exception as e:
            return {"error": "invalid index", "detail": str(e)}

    def get_selected_devices(self):
        return {"input": self.selected_input, "output": self.selected_output}

    def get_gain_db(self):
        try:
            # avoid log10(0)
            if self.volume <= 0:
                gain_db = -999.0
            else:
                gain_db = 20.0 * math.log10(float(self.volume))
            return {"gain_db": float(gain_db)}
        except Exception as e:
            return {"error": str(e)}

    def get_levels(self):
        """Return recent input/output levels (linear RMS and dB)."""
        try:
            # Prefer pipeline/bypass controller levels when available
            in_rms = 0.0
            out_rms = 0.0
            try:
                bypass_controller = getattr(self, "_bypass_controller", None)
                if bypass_controller is not None and bypass_controller.is_running():
                    lv = bypass_controller.get_levels()
                    in_rms = float(lv.get("input_rms", 0.0))
                    out_rms = float(lv.get("output_rms", 0.0))
                else:
                    # fall back to recorder/last measured
                    try:
                        in_rms = float(
                            getattr(self._recorder, "last_input_rms", 0.0) or 0.0
                        )
                    except Exception:
                        in_rms = float(self.last_input_rms or 0.0)
                    out_rms = float(self.last_output_rms or 0.0)
            except Exception:
                in_rms = float(self.last_input_rms or 0.0)
                out_rms = float(self.last_output_rms or 0.0)
            pipeline = self._transcription.session.meter_pipeline
            if pipeline is not None:
                in_rms = pipeline.get_levels()["input_rms"]
            in_db = 20.0 * math.log10(in_rms + 1e-12)
            out_db = 20.0 * math.log10(out_rms + 1e-12)
            return {
                "input_rms": in_rms,
                "output_rms": out_rms,
                "input_db": float(in_db),
                "output_db": float(out_db),
            }
        except Exception as e:
            return {"error": str(e)}

    # Sink management -------------------------------------------------
    def register_sink(self, sink_callable):
        """Register a sink callable that will be invoked with processed frames.

        The callable will be called as sink(frames).
        Returns an integer sink id which can be used to unregister.
        """
        try:
            return self._sink_mgr.register(sink_callable)
        except Exception as e:
            return {"error": str(e)}

    def unregister_sink(self, sid):
        try:
            return self._sink_mgr.unregister(sid)
        except Exception as e:
            return {"error": str(e)}

    def _dispatch_sinks(self, frames):
        """Call all registered sinks with a copy of frames (non-blocking).

        Exceptions in sinks are caught and ignored to avoid destabilizing the
        audio callback.
        """
        try:
            return self._sink_mgr.dispatch(frames)
        except Exception:
            pass

    def transcription(self, action, data=None):
        try:
            return self._transcription.action(self, action, data or {})
        except Exception as exc:
            return {"error": str(exc) or "操作に失敗しました"}

    def desktop(self, action="status", data=None):
        try:
            if action == "status":
                return (
                    self._desktop.status()
                    if self._desktop
                    else self._activity(include_record_elapsed=True)
                )
            if action == "mute":
                return self._toggle_mute()
            if action == "configure" and self._desktop:
                self._desktop.configure(data)
                return {"ok": True}
            raise ValueError("未対応の操作です")
        except (OSError, ValueError, RuntimeError) as exc:
            return {"error": str(exc)}

    def _toggle_mute(self):
        with self._transcription.lock:
            controller = self._bypass_controller
            controller.muted = not controller.muted
            return {"muted": controller.muted}

    def _activity(self, *, include_record_elapsed=False):
        controller = self._bypass_controller
        session = self._transcription.session
        if controller.is_running():
            with self._transcription.lock:
                if not controller.check_stream():
                    self.stop_bypass()
        with self._transcription.lock, self._record_lock:
            if self._recorder.is_recording():
                self._recorder.check_stream()
            record_state = self._recorder.status()
            record_state["recording"] = self._recorder.is_recording()
            transcribing = session.active
            if include_record_elapsed:
                record_state["record_elapsed_seconds"] = (
                    self._recorder.elapsed_seconds()
                )
                record_state["diagnostic_mode"] = self._transcription.diagnostic_mode(
                    transcribing
                )
        return dict(
            running=self.is_running()["running"],
            transcribing=transcribing,
            muted=controller.muted,
            asr_error=session.error,
            stream_error=controller.error,
            voice=controller.voice.status(),
            **record_state,
        )

    def obs(self, action, data=None):
        import webbrowser

        with self._transcription.lock:
            try:
                if self._transcription.closed:
                    raise ValueError("アプリを終了しています")
                if action == "configure":
                    self._subtitles.configure(data["enabled"], data["style"])
                elif action == "open":
                    if not webbrowser.open(self._subtitles.status()["url"]):
                        raise OSError("ブラウザを開けませんでした")
                elif action != "status":
                    raise ValueError("未対応の操作です")
                return self._subtitles.status()
            except (OSError, ValueError, TypeError, KeyError) as exc:
                return {**self._subtitles.status(), "error": str(exc)}

    def _close(self):
        with ExitStack() as cleanup:
            cleanup.callback(self._subtitles.close)
            cleanup.callback(self._sink_mgr.close)
            cleanup.callback(self._recorder.close)
            cleanup.callback(self._transcription.close)
            cleanup.callback(self.stop_record)
            cleanup.callback(self.stop_bypass)
            # Stop capture before waiting for model downloads, inference or conversion.
            self._transcription.begin_close()

    def preset(self, action, data=None):
        data = data or {}
        selected, name = data.get("selected"), data.get("name")
        try:
            if action == "list":
                return self._presets.list()
            if action == "apply":
                self._apply_settings(self._presets.get(selected))
                self._maybe_apply_pipeline_settings()
                name = selected
            elif action in ("create", "update"):
                name = self._presets.store(
                    selected if action == "update" else name,
                    self._collect_settings(),
                    update=action == "update",
                )
            elif action in ("rename", "duplicate"):
                name = self._presets.edit(
                    selected, name or "", duplicate=action == "duplicate"
                )
            elif action == "delete":
                name = self._presets.edit(selected)
            elif action in ("import", "export"):
                name = self._preset_dialog(action, selected)
            else:
                raise ValueError("未対応のプリセット操作です")
            return {"ok": True, "name": name}
        except Exception as exc:
            return {"error": str(exc) or "プリセットの操作に失敗しました"}

    def _preset_dialog(self, action, selected):
        from pathlib import Path

        from webview import FileDialog

        if self._window is None:
            raise ValueError("ウィンドウが開いていません")
        exporting = action == "export"
        paths = self._window.create_file_dialog(
            FileDialog.SAVE if exporting else FileDialog.OPEN,
            save_filename="live-subtitle-generator-preset.json",
            file_types=("JSON (*.json)",),
        )
        if not paths:
            return None
        path = Path(paths[0] if isinstance(paths, (list, tuple)) else paths)
        if exporting:
            if path.suffix.lower() != ".json":
                path = path.with_name(path.name + ".json")
            self._presets.export_file(selected, path)
            return selected
        return self._presets.import_file(path)

    def set_gain_db(self, db):
        try:
            dbf = float(db)
            if not math.isfinite(dbf) or not -120.0 <= dbf <= 60.0:
                raise ValueError("ゲインは −120〜60 dB の範囲で指定してください")
            self.volume = float(10.0 ** (dbf / 20.0))
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {"gain_db": dbf}
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    def get_gate_settings(self):
        try:
            return {
                "enabled": bool(self.gate_enabled),
                "threshold_db": float(self.gate_threshold_db),
                "attack_ms": float(self.gate_attack_ms),
                "release_ms": float(self.gate_release_ms),
            }
        except Exception as e:
            return {"error": str(e)}

    def set_gate_enabled(self, enabled):
        self.gate_enabled = bool(enabled)
        self._maybe_apply_pipeline_settings()
        return {"enabled": self.gate_enabled}

    def set_gate_release_ms(self, ms):
        try:
            self.gate_release_ms = float(ms)
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {"release_ms": self.gate_release_ms}
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    def set_gate_strength(self, strength):
        try:
            s = self._to_strength01(strength)
            self.gate_threshold_db = -70.0 + (45.0 * s)
            self.gate_attack_ms = 8.0
            self.gate_release_ms = 120.0
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {
                "strength": s,
                "threshold_db": self.gate_threshold_db,
            }
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    # High-pass filter API
    def get_hpf_settings(self):
        try:
            return {
                "enabled": bool(self.hpf_enabled),
                "cutoff_hz": float(self.hpf_cutoff_hz),
            }
        except Exception as e:
            return {"error": str(e)}

    # Noise reduction (noisereduce) API
    def get_nr_settings(self):
        try:
            return {
                "enabled": bool(self.nr_enabled),
                "strength": float(self.nr_strength),
            }
        except Exception as e:
            return {"error": str(e)}

    def set_nr_enabled(self, enabled):
        try:
            self.nr_enabled = bool(enabled)
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {"enabled": self.nr_enabled}
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    def set_nr_strength(self, strength):
        try:
            s = self._to_strength01(strength)
            self.nr_strength = s
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {"strength": self.nr_strength}
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    # Final noise adjustment (post-gain de-hiss) API
    def get_final_noise_settings(self):
        try:
            return {
                "enabled": bool(self.dehiss_enabled),
                "strength": float(self.dehiss_strength),
                "threshold_db": float(self.dehiss_threshold_db),
                "lpf_hz": float(self.dehiss_lpf_hz),
            }
        except Exception as e:
            return {"error": str(e)}

    def set_final_noise_enabled(self, enabled):
        try:
            self.dehiss_enabled = bool(enabled)
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {"enabled": self.dehiss_enabled}
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    def set_final_noise_strength(self, strength):
        try:
            s = self._to_strength01(strength)
            self.dehiss_strength = s
            # stronger setting: slightly higher threshold and lower LPF cutoff
            self.dehiss_threshold_db = -64.0 + (16.0 * s)
            self.dehiss_lpf_hz = 12000.0 - (5000.0 * s)
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {
                "strength": self.dehiss_strength,
                "threshold_db": self.dehiss_threshold_db,
                "lpf_hz": self.dehiss_lpf_hz,
            }
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    # Compressor API
    def get_compressor_settings(self):
        try:
            return {
                "enabled": bool(self.comp_enabled),
                "threshold_db": float(self.comp_threshold_db),
                "ratio": float(self.comp_ratio),
                "attack_ms": float(self.comp_attack_ms),
                "release_ms": float(self.comp_release_ms),
                "makeup_db": float(self.comp_makeup_db),
            }
        except Exception as e:
            return {"error": str(e)}

    def set_compressor_enabled(self, enabled):
        try:
            self.comp_enabled = bool(enabled)
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {"enabled": self.comp_enabled}
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    def set_compressor_threshold_db(self, db):
        try:
            self.comp_threshold_db = float(db)
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {"threshold_db": self.comp_threshold_db}
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    def set_compressor_ratio(self, ratio):
        try:
            r = float(ratio)
            if r < 1.0:
                return {"error": "ratio must be >= 1.0"}
            self.comp_ratio = r
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {"ratio": self.comp_ratio}
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    def set_compressor_attack_ms(self, ms):
        try:
            m = float(ms)
            if m <= 0:
                return {"error": "attack must be > 0"}
            self.comp_attack_ms = m
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {"attack_ms": self.comp_attack_ms}
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    def set_compressor_release_ms(self, ms):
        try:
            m = float(ms)
            if m <= 0:
                return {"error": "release must be > 0"}
            self.comp_release_ms = m
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {"release_ms": self.comp_release_ms}
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    def set_compressor_makeup_db(self, db):
        try:
            self.comp_makeup_db = float(db)
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {"makeup_db": self.comp_makeup_db}
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    def set_compressor_strength(self, strength):
        try:
            s = self._to_strength01(strength)
            self.comp_ratio = 2.0 + (6.0 * s)
            self.comp_threshold_db = -12.0 - (20.0 * s)
            self.comp_attack_ms = 8.0
            self.comp_release_ms = 120.0
            self.comp_makeup_db = 0.0 + (4.0 * s)
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {
                "strength": s,
                "ratio": self.comp_ratio,
                "threshold_db": self.comp_threshold_db,
                "makeup_db": self.comp_makeup_db,
            }
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    def set_hpf_enabled(self, enabled):
        try:
            self.hpf_enabled = bool(enabled)
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {"enabled": self.hpf_enabled}
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    def set_hpf_cutoff_hz(self, hz):
        try:
            hzf = float(hz)
            if hzf <= 0:
                return {"error": "cutoff must be > 0"}
            self.hpf_cutoff_hz = hzf
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {"cutoff_hz": self.hpf_cutoff_hz}
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    def set_hpf_strength(self, strength):
        try:
            s = self._to_strength01(strength)
            self.hpf_cutoff_hz = 50.0 + (150.0 * s)
            try:
                self._maybe_apply_pipeline_settings()
            except Exception:
                pass
            return {
                "strength": s,
                "cutoff_hz": self.hpf_cutoff_hz,
            }
        except Exception as e:
            return {"error": "invalid value", "detail": str(e)}

    def is_running(self):
        try:
            bypass_controller = getattr(self, "_bypass_controller", None)
            if bypass_controller is not None:
                return {"running": bool(bypass_controller.is_running())}
        except Exception:
            pass
        return {"running": self.stream is not None}

    def start_bypass(self):
        with self._transcription.lock:
            if self._transcription.closed:
                return {"error": "アプリを終了しています"}
            session = self._transcription.session
            if session.active and isinstance(session.source, MicrophoneSource):
                return {
                    "error": "マイク文字起こしを停止してからバイパスを開始してください"
                }
            return self._start_bypass()

    def _start_bypass(self):
        try:
            defaults = audio_device.get_default_device() or []
            selected = [self.selected_input, self.selected_output]
            for index, default in enumerate(defaults[:2]):
                if selected[index] is None:
                    selected[index] = default
            return self._bypass_controller.start(*selected)
        except Exception as exc:
            self._logger.exception("Could not select bypass devices")
            return {"error": str(exc)}

    def stop_bypass(self):
        with self._transcription.lock:
            session = self._transcription.session
            if (
                isinstance(session.source, MicrophoneSource)
                and session.source.bypass is not None
            ):
                session.stop()
            return self._stop_bypass()

    def _stop_bypass(self):
        try:
            self._logger.info("API: stop_bypass requested")
            bypass_controller = getattr(self, "_bypass_controller", None)
            if bypass_controller is not None:
                return bypass_controller.stop()
        except Exception as exc:
            self._logger.exception("Could not stop bypass")
            return {"error": str(exc)}
        return {"error": "not running"}
