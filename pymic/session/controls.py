# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""pywebview actions for transcription, models, and native file dialogs."""

import importlib.util
import json
import sys
import threading
from pathlib import Path

from ..audio import device as audio_device
from ..audio.sources import AudioFileSource, MicrophoneSource
from ..config.settings import write_json_atomic
from ..paths import application_directory, portable_path, resolve_path
from ..transcription.model_manager import (
    CATALOG,
    ModelManager,
)
from .diagnostics import events, load_session, package_version, read_interval
from .transcription import TranscriptionSession

_UNCHANGED = object()


class TranscriptionControls:
    def __init__(self, preferences=None, session=None):
        self.preferences = (
            preferences
            or application_directory() / ".pymic_data" / "transcription.json"
        )
        self.session = session or TranscriptionSession()
        self.lock = threading.RLock()
        self.wav = None
        self.source_kind = "mic"
        self._diagnostic_armed = False
        self.timestamps = False
        self.closed = False
        self.session_root = application_directory() / "sessions"
        self.opened_session = None
        self.preference_error = None
        self._download_handled = False
        implicit_model = False
        try:
            data = json.loads(self.preferences.read_text(encoding="utf-8"))
            self.root = resolve_path(data.get("root") or "models")
            self.session_root = resolve_path(data.get("session_root") or "sessions")
            self.external = (
                resolve_path(data["external"]) if data.get("external") else None
            )
            self.model = data.get("model")
            self.language = data.get("language", "ja")
            self.device = data.get("device", "cpu")
            if (
                self.model not in (*CATALOG, "external", None)
                or self.device not in ("cpu", "cuda")
                or self.language not in ("ja", "en", "auto")
            ):
                raise ValueError("設定値が無効です")
            self.timestamps = data.get("timestamps") is True
            implicit_model = "model" not in data
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            self.root, self.external = resolve_path("models"), None
            self.model, self.language, self.device = None, "ja", "cpu"
            if not isinstance(exc, FileNotFoundError):
                self.preference_error = str(exc)
            else:
                implicit_model = True
        self.manager = ModelManager(self.root)
        if implicit_model and any(
            row["id"] == "small" and row["ready"] for row in self.manager.models()
        ):
            self.model = "small"

    def _save(self, *, root, external, model, language, device):
        data = dict(
            timestamps=self.timestamps,
            root=portable_path(root),
            session_root=portable_path(self.session_root),
            external=portable_path(external) if external else None,
            model=model,
            language=language,
            device=device,
        )
        self.preference_error = None
        try:
            write_json_atomic(self.preferences, data)
        except OSError as exc:
            self.preference_error = (
                f"設定はこの起動中のみ有効です。保存できませんでした ({exc})"
            )
        self.root, self.external, self.model, self.language, self.device = (
            root,
            external,
            model,
            language,
            device,
        )

    def _configure(
        self,
        *,
        root=None,
        external=_UNCHANGED,
        model=_UNCHANGED,
        language=None,
        device=None,
    ):
        if self.session.active:
            raise ValueError("設定を変更するには文字起こしを停止してください")
        if root is not None and self.manager.status()["state"] in (
            "downloading",
            "cancelling",
        ):
            raise ValueError("ダウンロードの終了を待ってください")
        root = root or self.root
        self._save(
            root=root,
            external=self.external if external is _UNCHANGED else external,
            model=self.model if model is _UNCHANGED else model,
            language=language or self.language,
            device=device or self.device,
        )
        if root != self.manager.root:
            self.manager = ModelManager(root)
            self._download_handled = False

    def _model_loader(self, model):
        if model == "external":
            if self.external is None:
                raise ValueError("既存モデルのフォルダーを指定してください")
            path = self.manager.validate_local(self.external)
            manager = self.manager
            return lambda: manager.validate_local(path)
        if model is None:
            raise ValueError("モデル管理で使用モデルを選択してください")
        manager = self.manager
        manager.local_model(model)
        return lambda: manager.verify_catalog(model)

    @staticmethod
    def _model_problem(model, models, external_error):
        if model is None:
            return "モデル管理で使用モデルを選択してください。"
        if model == "external":
            return external_error
        row = next(row for row in models if row["id"] == model)
        if row["ready"]:
            return None
        if row["installed"]:
            return f"Whisper {model} のファイルが不足または破損しています。"
        return f"Whisper {model} が導入されていません。"

    def _model_snapshot(self):
        models, download = self.manager.snapshot()
        external_error = self.manager.local_problem(self.external)
        problem = self._model_problem(self.model, models, external_error)
        if (
            download["state"] == "complete"
            and not self._download_handled
            and (not problem or not self.session.active)
        ):
            name = download["model"]
            if problem and not self._model_problem(name, models, external_error):
                self._configure(model=name)
                problem = None
            self._download_handled = True
        return models, download, external_error, problem

    def configure_session(self, data):
        model = data.get("model", self.model)
        language = data.get("language")
        device = data.get("device")
        if (
            model not in (*CATALOG, "external", None)
            or language not in ("ja", "en", "auto")
            or device not in ("cpu", "cuda")
        ):
            raise ValueError("文字起こし設定を確認してください")
        source = data.get("source")
        if source not in ("mic", "wav"):
            raise ValueError("入力ソースを選択してください")
        if self.session.active:
            raise ValueError("設定を変更するには文字起こしを停止してください")
        if model is not None and model != self.model:
            self._model_loader(model)
        if (model, language, device) != (self.model, self.language, self.device):
            self._configure(model=model, language=language, device=device)
        self.source_kind = source

    def diagnostic_mode(self, active):
        return self._diagnostic_armed or (
            active and self.session.diagnostics is not None
        )

    @staticmethod
    def _microphone_index(api):
        index = api.selected_input
        if index is None:
            default = audio_device.get_default_device()
            index = default[0] if default else None
        return index if index is not None and index >= 0 else None

    def start(self, api, data):
        self._model_snapshot()
        self.configure_session(data)
        load_model = self._model_loader(self.model)
        if self.source_kind == "wav":
            if self.wav is None:
                raise ValueError("WAV ファイルを選択してください")
            source = AudioFileSource(self.wav)
        else:
            bypass = api._bypass_controller
            if bypass is not None and bypass.is_running():
                source = MicrophoneSource(api.selected_input, bypass=bypass)
            else:
                index = self._microphone_index(api)
                if index is None:
                    raise ValueError("入力マイクを選択してください")
                source = MicrophoneSource(index)
        recording = None
        if self._diagnostic_armed:
            recording = dict(
                root=self.session_root,
                detailed=True,
                metadata=dict(
                    model=self.model,
                    model_revision=CATALOG[self.model][0]
                    if self.model in CATALOG
                    else None,
                    model_path=str(
                        self.external
                        if self.model == "external"
                        else self.root / self.model
                    ),
                    language=None if self.language == "auto" else self.language,
                    device=self.device,
                    compute_type="int8" if self.device == "cpu" else "float16",
                    cpu_threads=4,
                    faster_whisper=package_version("faster-whisper"),
                    input_device=api.selected_input,
                    output_device=api.selected_output,
                    source=self.source_kind,
                    settings=api._collect_pipeline_settings(),
                    vad=dict(
                        engine="webrtcvad",
                        mode=2,
                        frame_samples=480,
                        preroll_frames=10,
                        silence_frames=17,
                        max_frames=500,
                    ),
                    inference=dict(beam_size=5, condition_on_previous_text=False),
                ),
            )
        self.session.start(
            source,
            load_model,
            None if self.language == "auto" else self.language,
            self.device,
            api._collect_pipeline_settings(),
            **({"recording": recording} if recording else {}),
        )
        self._diagnostic_armed = False

    def status(self, data, api=None):
        models, download, external_error, model_error = self._model_snapshot()
        session = self.session.status(int(data.get("after", 0)))
        return dict(
            **session,
            session_root=str(self.session_root),
            root=str(self.root),
            diagnostic_mode=self.diagnostic_mode(session["active"]),
            timestamps=self.timestamps,
            source=self.source_kind,
            mic_ready=api is None
            or (
                api._bypass_controller is not None
                and api._bypass_controller.is_running()
            )
            or self._microphone_index(api) is not None,
            wav=str(self.wav) if self.wav else None,
            external=str(self.external) if self.external else None,
            external_error=external_error,
            model=self.model,
            model_error=model_error,
            language=self.language,
            device=self.device,
            models=models,
            download=download,
            dependency=importlib.util.find_spec("faster_whisper") is not None,
            preference_error=self.preference_error,
        )

    def action(self, api, action, data):
        if action in (
            "choose_wav",
            "choose_root",
            "choose_external",
            "export",
            "choose_session_root",
            "open_session",
        ):
            return self._dialog_action(api, action, data)
        with self.lock:
            if self.closed:
                raise ValueError("アプリを終了しています")
            if action == "session_page":
                if self.opened_session is None:
                    raise ValueError("セッションを開いてください")
                page = max(0, int(data.get("page", 0)))
                rows = []
                count = 0
                for event in events(self.opened_session):
                    if event["kind"] == "result":
                        if page * 200 <= count < (page + 1) * 200:
                            rows.append(event["segment"])
                        count += 1
                return dict(
                    manifest=load_session(self.opened_session),
                    segments=rows,
                    page=page,
                    count=count,
                )
            if action == "session_detail":
                if self.opened_session is None:
                    raise ValueError("セッションを開いてください")
                uid = data.get("utterance_id")
                return dict(
                    events=[
                        e
                        for e in events(self.opened_session)
                        if e.get("utterance_id") == uid
                        and e["kind"] in ("utterance", "recognition")
                    ]
                )
            if action == "play_session":
                if self.opened_session is None:
                    raise ValueError("セッションを開いてください")
                import sounddevice as sd

                rate, samples, covered = read_interval(
                    self.opened_session,
                    data.get("route"),
                    float(data["start"]),
                    float(data["end"]),
                )
                sd.play(samples, rate, blocking=False)
                return dict(covered=covered, rate=rate)
            if action == "stop_playback":
                import sounddevice as sd

                sd.stop()
                return dict(ok=True)
            if action == "status":
                return self.status(data, api)
            if action == "set_diagnostic_mode":
                with api._record_lock:
                    if (
                        self.session.active
                        or api._recorder.is_recording()
                        or api._recorder.status()["converting"]
                    ):
                        raise ValueError("録音と文字起こしの終了後に変更してください")
                    self._diagnostic_armed = data.get("enabled") is True
                    return {"diagnostic_mode": self._diagnostic_armed}
            if action == "start":
                self.start(api, data)
            elif action == "set_timestamps":
                self.timestamps = bool(data.get("timestamps"))
                self._save(
                    root=self.root,
                    external=self.external,
                    model=self.model,
                    language=self.language,
                    device=self.device,
                )
            elif action == "configure":
                self.configure_session(data)
            elif action == "toggle_desktop":
                if self.session.active:
                    self.session.stop()
                else:
                    self.start(
                        api,
                        dict(
                            language=self.language,
                            device=self.device,
                            source=self.source_kind,
                        ),
                    )
            elif action in ("stop", "cancel"):
                self.session.stop(cancel=action == "cancel")
            elif action == "clear":
                self.session.clear()
            elif action == "copy":
                content = self.session.transcript("txt", bool(data.get("timestamps")))
                native = getattr(api._window, "native", None)
                if content and sys.platform == "win32" and hasattr(native, "Invoke"):
                    from System import Action
                    from System.Windows.Forms import Clipboard

                    native.Invoke(Action(lambda: Clipboard.SetText(content)))
                    return {"copied": True}
                return {"text": content}
            elif action == "download":
                self._model_snapshot()
                self.manager.download(data.get("model"))
                self._download_handled = False
            elif action == "cancel_download":
                self.manager.cancel()
            elif action == "select_model":
                name = data.get("model")
                if name not in (*CATALOG, "external"):
                    raise ValueError("使用するモデルを選択してください")
                self._model_loader(name)
                self._configure(model=name)
            elif action == "clear_external":
                self._model_snapshot()
                self._configure(
                    external=None,
                    model=None if self.model == "external" else self.model,
                )
            elif action == "delete":
                if self.session.active:
                    raise ValueError("モデルを削除するには文字起こしを停止してください")
                self._model_snapshot()
                name = data.get("model")
                path = self.manager.root / name if name in CATALOG else None
                if path is not None and path.resolve() == self.external:
                    raise ValueError("既存モデルとして指定されているフォルダーです")
                self.manager.delete(name)
                if self.model == name:
                    self._configure(model=None)
            else:
                raise ValueError("未対応の操作です")
            return {"ok": True}

    def _dialog_action(self, api, action, data):
        import webview

        window = api._window
        if window is None:
            raise RuntimeError("ウィンドウが開いていません")
        if action == "export":
            format = data.get("format")
            content = self.session.transcript(format, bool(data.get("timestamps")))
            selected = window.create_file_dialog(
                webview.FileDialog.SAVE,
                save_filename=f"transcript.{format}",
                file_types=(f"{format.upper()} (*.{format})",),
            )
            if selected:
                path = Path(
                    selected[0] if isinstance(selected, (tuple, list)) else selected
                )
                path = (
                    path
                    if path.suffix.lower() == f".{format}"
                    else path.with_name(f"{path.name}.{format}")
                )
                path.write_text(content, encoding="utf-8", newline="\n")
            return {"saved": bool(selected)}
        if action == "choose_wav":
            selected = window.create_file_dialog(
                webview.FileDialog.OPEN, file_types=("PCM WAV (*.wav)",)
            )
        else:
            selected = window.create_file_dialog(webview.FileDialog.FOLDER)
        if selected:
            path = Path(
                selected[0] if isinstance(selected, (tuple, list)) else selected
            ).resolve()
            with self.lock:
                if self.closed or self.session.active:
                    raise ValueError("文字起こしが停止している間に変更してください")
                if action == "choose_session_root":
                    self.session_root = path
                    self._save(
                        root=self.root,
                        external=self.external,
                        model=self.model,
                        language=self.language,
                        device=self.device,
                    )
                elif action == "open_session":
                    load_session(path)
                    self.opened_session = path
                elif action == "choose_wav":
                    self.wav = path
                elif action == "choose_root":
                    self._model_snapshot()
                    self._configure(root=path)
                else:
                    self.manager.validate_local(path)
                    if path != self.external:
                        self._model_snapshot()
                        self._configure(external=path)
        return {"selected": bool(selected)}

    def begin_close(self):
        with self.lock:
            self.closed = True
            self._diagnostic_armed = False
            self.session.stop(cancel=True)
            self.manager.cancel()

    def close(self):
        self.begin_close()
        with self.lock:
            try:
                self.session.close()
            finally:
                self.manager.close()
                self._model_snapshot()
