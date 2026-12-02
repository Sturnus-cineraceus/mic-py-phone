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
        try:
            data = json.loads(self.preferences.read_text(encoding="utf-8"))
            self.root = resolve_path(data.get("root") or "models")
            self.session_root = resolve_path(data.get("session_root") or "sessions")
            self.external = (
                resolve_path(data["external"]) if data.get("external") else None
            )
            self.model = data.get("model", "small")
            self.language = data.get("language", "ja")
            self.device = data.get("device", "cpu")
            if (
                self.model not in (*CATALOG, "external")
                or self.device not in ("cpu", "cuda")
                or self.language not in ("ja", "en", "auto")
            ):
                raise ValueError("設定値が無効です")
            self.timestamps = data.get("timestamps") is True
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            self.root, self.external = resolve_path("models"), None
            self.model, self.language, self.device = "small", "ja", "cpu"
            if not isinstance(exc, FileNotFoundError):
                self.preference_error = str(exc)
        self.manager = ModelManager(self.root)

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
        self, *, root=None, external=None, model=None, language=None, device=None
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
            external=external or self.external,
            model=model or self.model,
            language=language or self.language,
            device=device or self.device,
        )
        if root != self.manager.root:
            self.manager = ModelManager(root)

    def _model_loader(self):
        if self.model == "external":
            if self.external is None:
                raise ValueError("既存モデルのフォルダーを指定してください")
            path = self.external
            return lambda: self.manager.validate_local(path)
        model, manager = self.model, self.manager
        manager.local_model(model)
        return lambda: manager.verify_catalog(model)

    def configure_session(self, data):
        model = data.get("model")
        language = data.get("language")
        device = data.get("device")
        if (
            model not in (*CATALOG, "external")
            or language not in ("ja", "en", "auto")
            or device not in ("cpu", "cuda")
        ):
            raise ValueError("文字起こし設定を確認してください")
        source = data.get("source")
        if source not in ("mic", "wav"):
            raise ValueError("入力ソースを選択してください")
        if self.session.active:
            raise ValueError("設定を変更するには文字起こしを停止してください")
        if (model, language, device) != (self.model, self.language, self.device):
            self._configure(model=model, language=language, device=device)
        self.source_kind = source

    def diagnostic_mode(self, active):
        return self._diagnostic_armed or (
            active and self.session.diagnostics is not None
        )

    def start(self, api, data):
        self.configure_session(data)
        if self.source_kind == "wav":
            if self.wav is None:
                raise ValueError("WAV ファイルを選択してください")
            source = AudioFileSource(self.wav)
        else:
            bypass = api._bypass_controller
            if bypass is not None and bypass.is_running():
                source = MicrophoneSource(api.selected_input, bypass=bypass)
            else:
                default = audio_device.get_default_device() or []
                index = api.selected_input
                if index is None and default:
                    index = default[0]
                if index is None or index < 0:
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
            self._model_loader(),
            None if self.language == "auto" else self.language,
            self.device,
            api._collect_pipeline_settings(),
            **({"recording": recording} if recording else {}),
        )
        self._diagnostic_armed = False

    def status(self, data):
        session = self.session.status(int(data.get("after", 0)))
        return dict(
            **session,
            session_root=str(self.session_root),
            root=str(self.root),
            diagnostic_mode=self.diagnostic_mode(session["active"]),
            timestamps=self.timestamps,
            source=self.source_kind,
            wav=str(self.wav) if self.wav else None,
            external=str(self.external) if self.external else None,
            model=self.model,
            language=self.language,
            device=self.device,
            models=self.manager.models(),
            download=self.manager.status(),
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
                return self.status(data)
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
                            model=self.model,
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
                self.manager.download(data.get("model"))
            elif action == "cancel_download":
                self.manager.cancel()
            elif action == "delete":
                if self.session.active:
                    raise ValueError("モデルを削除するには文字起こしを停止してください")
                name = data.get("model")
                path = self.manager.root / name if name in CATALOG else None
                if path is not None and path.resolve() == self.external:
                    raise ValueError("既存モデルとして指定されているフォルダーです")
                self.manager.delete(name)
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
                    self._configure(root=path)
                else:
                    self.manager.validate_local(path)
                    self._configure(external=path, model="external")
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
