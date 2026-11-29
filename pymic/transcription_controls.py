"""pywebview actions for transcription, models, and native file dialogs."""

import importlib.util
import json
from pathlib import Path
import sys
import threading

from . import audio_device
from .audio_sources import AudioFileSource, MicrophoneSource
from .model_manager import (
    CATALOG,
    ModelManager,
    application_directory,
    portable_path,
    resolve_path,
)
from .transcription_session import TranscriptionSession
from .settings_manager import write_json_atomic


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
        self.closed = False
        self.preference_error = None
        try:
            data = json.loads(self.preferences.read_text(encoding="utf-8"))
            self.root = resolve_path(data.get("root") or "models")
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
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            self.root, self.external = resolve_path("models"), None
            self.model, self.language, self.device = "small", "ja", "cpu"
            if not isinstance(exc, FileNotFoundError):
                self.preference_error = str(exc)
        self.manager = ModelManager(self.root)

    def _save(self, *, root, external, model, language, device):
        data = dict(
            root=portable_path(root),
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
                    raise ValueError("音声画面でマイクを選択してください")
                source = MicrophoneSource(index)
        self.session.start(
            source,
            self._model_loader(),
            None if self.language == "auto" else self.language,
            self.device,
            api._collect_settings(),
        )

    def status(self, data):
        return dict(
            **self.session.status(int(data.get("after", 0))),
            root=str(self.root),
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
        if action in ("choose_wav", "choose_root", "choose_external", "export"):
            return self._dialog_action(api, action, data)
        with self.lock:
            if self.closed:
                raise ValueError("アプリを終了しています")
            if action == "status":
                return self.status(data)
            if action == "start":
                self.start(api, data)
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
                content = self.session.transcript("txt")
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
            content = self.session.transcript(format)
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
                if action == "choose_wav":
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
            self.session.stop(cancel=True)
            self.manager.cancel()

    def close(self):
        self.begin_close()
        with self.lock:
            try:
                self.session.close()
            finally:
                self.manager.close()
