# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import hashlib
import io
import json
import threading
from functools import partial
import wave

import numpy as np
import pytest
from pymic.api import Api
from pymic.transcription.engine import MockTranscriptionEngine
from pymic.transcription.worker import TranscriptSegment, TranscriptionWorker
from pymic.transcription.vad import UtteranceDetector
from pymic.session.controls import TranscriptionControls
from pymic.session.transcription import TranscriptionSession
from pymic.transcription import model_manager


CONFIG = dict(source="wav", model="external", language="ja", device="cpu")


def application(tmp_path, engine, monkeypatch):
    model = tmp_path / "local-model"
    model.mkdir()
    for name in ("config.json", "tokenizer.json", "model.bin", "vocabulary.txt"):
        (model / name).write_text("{}", encoding="utf-8")
    wav = tmp_path / "speech.wav"
    with wave.open(str(wav), "wb") as file:
        file.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        file.writeframes(np.full(4000, 12000, dtype="<i2").tobytes())
    session = TranscriptionSession(
        lambda path, device: engine,
        partial(
            TranscriptionWorker,
            max_queue=1,
            detector_factory=lambda: UtteranceDetector(lambda _: True),
        ),
    )
    api = Api()
    controls = TranscriptionControls(tmp_path / "preferences.json", session)
    api._transcription = controls
    controls.external = model
    controls.wav = wav
    return api


def no_io(*args, **kwargs):
    raise AssertionError(
        "WAV recognition attempted to open a device or use the network"
    )


def test_diagnostic_mode_is_not_restored_from_preferences(tmp_path, monkeypatch):
    api = application(tmp_path, MockTranscriptionEngine(), monkeypatch)
    controls = api._transcription
    controls.session_root = tmp_path / "sessions"
    arm = {"enabled": True}
    assert api.transcription("set_diagnostic_mode", arm) == {"diagnostic_mode": True}
    assert api.desktop()["diagnostic_mode"]
    assert api.transcription("set_timestamps", {"timestamps": True})["ok"]
    settings = json.loads(controls.preferences.read_text(encoding="utf-8"))
    assert {"record_session", "detailed", "diagnostic_mode"}.isdisjoint(settings)
    controls.preferences.write_text(
        json.dumps(
            dict(settings, record_session=True, detailed=True, diagnostic_mode=True)
        ),
        encoding="utf-8",
    )
    api._close()
    restored = TranscriptionControls(
        controls.preferences,
        TranscriptionSession(
            controls.session.engine_factory, controls.session.worker_factory
        ),
    )
    restored.wav = controls.wav
    restored.source_kind = "wav"
    api = Api()
    api._transcription = restored
    status = api.transcription("status")
    assert not status["diagnostic_mode"] and status["timestamps"]
    assert restored.session_root == controls.session_root
    assert api.transcription(
        "configure", dict(CONFIG, record_session=True, detailed=True)
    )["ok"]
    assert api.transcription("toggle_desktop")["ok"]
    restored.session.thread.join(5)
    assert restored.session.state == "stopped"
    assert not restored.session_root.exists()


def test_noise_gate_control_updates_settings(monkeypatch):
    api = Api()
    applied = []
    monkeypatch.setattr(
        api, "_maybe_apply_pipeline_settings", lambda: applied.append(api.gate_enabled)
    )
    for enabled in (True, False):
        assert api.set_gate_enabled(enabled) == {"enabled": enabled}
        assert api.get_easy_settings()["gate"]["enabled"] == enabled
    assert applied == [True, False]


def test_api_wav_eof_and_export_offline(tmp_path, monkeypatch):
    import webview

    monkeypatch.setattr("pymic.audio.device.create_input_stream", no_io)
    monkeypatch.setattr("pymic.audio.device.create_stream", no_io)
    monkeypatch.setattr("pymic.transcription.model_manager.urlopen", no_io)
    engine = MockTranscriptionEngine()
    api = application(tmp_path, engine, monkeypatch)
    act = api.transcription
    assert not act("status")["active"]
    assert act("start", CONFIG)["ok"]
    api._transcription.session.thread.join(5)
    status = act("status")
    assert status["state"] == "stopped" and status["dropped"] == 0
    assert status["segments"][0] == dict(
        id=1,
        start=0.0,
        end=0.5,
        text="テスト",
        language="ja",
        final=True,
        utterance_id="u00000001",
        diagnostics=None,
    )
    assert act("copy") == {"text": "テスト\n"}

    class Window:
        def create_file_dialog(self, dialog, **kwargs):
            assert dialog == webview.FileDialog.SAVE
            return (str(tmp_path / kwargs["save_filename"]),)

    api._window = Window()
    for format in ("txt", "srt", "json"):
        assert act("export", {"format": format}) == {"saved": True}
    assert (tmp_path / "transcript.txt").read_text(encoding="utf-8") == "テスト\n"
    assert "00:00:00,000 --> 00:00:00,500" in (tmp_path / "transcript.srt").read_text(
        encoding="utf-8"
    )
    assert (
        json.loads((tmp_path / "transcript.json").read_text(encoding="utf-8"))[0][
            "language"
        ]
        == "ja"
    )
    assert act("clear")["ok"]
    assert act("status")["segments"] == []
    api._close()
    assert engine.closed


def test_cancel_during_inference_discards_pending_and_releases(tmp_path, monkeypatch):
    entered, release = threading.Event(), threading.Event()

    class Engine(MockTranscriptionEngine):
        def transcribe(self, samples, language):
            entered.set()
            assert release.wait(5)
            yield 0, 0.5, "中止された結果"

    engine = Engine()
    api = application(tmp_path, engine, monkeypatch)
    controls = api._transcription
    controls.session_root = tmp_path / "sessions"
    session = controls.session
    assert api.transcription("set_diagnostic_mode", {"enabled": True})[
        "diagnostic_mode"
    ]
    assert api.transcription("start", CONFIG)["ok"]
    assert entered.wait(5)
    assert api.desktop()["diagnostic_mode"]
    assert api.transcription("set_diagnostic_mode", {"enabled": False}).get("error")
    assert api.transcription("cancel")["ok"]
    assert api.transcription("status")["state"] == "cancelling"
    assert api.transcription("start", CONFIG).get("error")
    release.set()
    session.thread.join(5)
    assert not session.active
    assert not session.worker.alive
    assert not session.source.alive
    assert engine.closed
    assert api.transcription("status")["state"] == "cancelled"
    assert not api.desktop()["diagnostic_mode"]
    assert api.transcription("copy")["text"] == ""
    api._close()


def test_long_sessions_bound_result_storage_and_polling():
    session = TranscriptionSession()
    for index in range(10005):
        session._append(TranscriptSegment(index, index + 1, "テスト", "ja"))
    status = session.status(0)
    assert status["minimum"] == 6 and status["evicted"] == 5
    assert [s["id"] for s in status["segments"]] == list(range(9806, 10006))
    assert session.transcript("txt").count("\n") == 10000
    session.clear()
    status = session.status(10005)
    assert status["minimum"] == 10006 and status["segments"] == []


def test_diagnostic_mode_records_one_transcription(tmp_path, monkeypatch):
    from pymic.session.diagnostics import events, load_session

    api = application(tmp_path, MockTranscriptionEngine(), monkeypatch)
    controls = api._transcription
    controls.session_root = tmp_path / "sessions"
    assert api.transcription("set_diagnostic_mode", {"enabled": True})[
        "diagnostic_mode"
    ]
    assert api.transcription("start", CONFIG)["ok"]
    controls.session.thread.join(5)
    path = controls.session.diagnostics.path
    manifest = load_session(path)
    assert manifest["state"] == "stopped" and manifest["detailed"]
    assert manifest["audio"]
    assert (path / "transcript.json").is_file()
    assert (path / "session.log").is_file()
    assert any(event["kind"] == "result" for event in events(path))
    assert not api.transcription("status")["diagnostic_mode"]
    assert api.transcription("start", CONFIG)["ok"]
    controls.session.thread.join(5)
    assert controls.session.diagnostics is None
    assert len(list(controls.session_root.iterdir())) == 1


def test_diagnostic_mode_cannot_change_during_recording(tmp_path, monkeypatch):
    api = application(tmp_path, MockTranscriptionEngine(), monkeypatch)
    assert not api.transcription("status")["diagnostic_mode"]
    monkeypatch.setattr(api._recorder, "is_recording", lambda: True)
    assert api.transcription("set_diagnostic_mode", {"enabled": True}).get("error")
    assert not api.transcription("status")["diagnostic_mode"]


@pytest.fixture
def model_controls(tmp_path, monkeypatch):
    files = {"model.bin": b"model", "config.json": b"{}", "tokenizer.json": b"{}"}
    manifest = {
        name: (len(data), hashlib.sha256(data).hexdigest())
        for name, data in files.items()
    }
    for name in ("small", "base"):
        monkeypatch.setitem(model_manager.CATALOG, name, ("fixture", manifest))
    monkeypatch.setattr(
        model_manager,
        "urlopen",
        lambda url, **_: io.BytesIO(files[url.rsplit("/", 1)[1]]),
    )
    monkeypatch.setattr("pymic.paths.application_directory", lambda: tmp_path)
    monkeypatch.setattr(
        "pymic.session.controls.application_directory", lambda: tmp_path
    )
    return TranscriptionControls(tmp_path / ".pymic_data" / "transcription.json")


def finish_download(controls, name):
    assert controls.action(None, "download", {"model": name})["ok"]
    controls.manager._thread.join(5)
    assert not controls.manager._thread.is_alive()
    return controls.status({})


@pytest.mark.parametrize("previous", [None, "small"])
def test_first_usable_download_is_selected_and_saved(model_controls, previous):
    controls = model_controls
    if previous:
        controls.preferences.parent.mkdir()
        controls.preferences.write_text(
            json.dumps({"model": previous}), encoding="utf-8"
        )
        controls = TranscriptionControls(controls.preferences)
    assert controls.status({})["model"] == previous
    assert controls.status({})["model_error"]
    with pytest.raises(ValueError):
        controls.action(None, "select_model", {"model": "base"})
    assert controls.status({})["model"] == previous
    status = finish_download(controls, "base")
    assert (status["model"], status["model_error"]) == ("base", None)
    assert TranscriptionControls(controls.preferences).status({})["model"] == "base"


def test_same_model_download_has_consistent_status(model_controls, monkeypatch):
    controls = model_controls
    controls.preferences.parent.mkdir()
    controls.preferences.write_text('{"model":"small"}', encoding="utf-8")
    controls = TranscriptionControls(controls.preferences)
    assert controls.status({})["model_error"]
    manager = controls.manager
    release = threading.Event()
    response = model_manager.urlopen

    def wait_for_scan(url, **kwargs):
        assert release.wait(5)
        return response(url, **kwargs)

    scan = manager.models

    def scan_during_download():
        rows = scan()
        release.set()
        # Without the snapshot lock the worker can publish completion here.
        if not manager._lock.locked():
            manager._thread.join(5)
        return rows

    monkeypatch.setattr(model_manager, "urlopen", wait_for_scan)
    controls.action(None, "download", {"model": "small"})
    with monkeypatch.context() as patch:
        patch.setattr(manager, "models", scan_during_download)
        during = controls.status({})
    assert during["download"]["state"] == "downloading"
    assert during["model"] == "small" and during["model_error"]
    manager._thread.join(5)
    complete = controls.status({})
    assert complete["download"]["state"] == "complete"
    assert complete["models"][0]["ready"]
    assert (complete["model"], complete["model_error"]) == ("small", None)


def test_switch_delete_and_restore_models(model_controls):
    controls = model_controls
    assert finish_download(controls, "small")["model"] == "small"
    assert finish_download(controls, "base")["model"] == "small"
    assert controls.action(None, "select_model", {"model": "base"})["ok"]
    assert controls.action(None, "delete", {"model": "small"})["ok"]
    assert controls.status({})["model"] == "base"
    assert TranscriptionControls(controls.preferences).status({})["model"] == "base"
    assert controls.action(None, "delete", {"model": "base"})["ok"]
    assert controls.status({})["model"] is None
    assert TranscriptionControls(controls.preferences).status({})["model"] is None


def test_legacy_default_model_and_unrelated_settings_are_kept(model_controls, tmp_path):
    controls = model_controls
    installed = finish_download(controls, "small")
    assert installed["models"][0]["ready"]
    controls.preferences.unlink()
    assert TranscriptionControls(controls.preferences).status({})["model"] == "small"
    sessions = tmp_path / "saved-sessions"
    sessions.mkdir()
    (sessions / "keep.json").touch()
    controls.preferences.write_text(
        json.dumps(
            dict(
                model="small",
                device="cuda",
                language="en",
                timestamps=True,
                root="models",
                session_root="saved-sessions",
            )
        ),
        encoding="utf-8",
    )
    restored = TranscriptionControls(controls.preferences)
    status = restored.status({})
    assert (status["model"], status["model_error"]) == ("small", None)
    assert (status["language"], status["device"], status["timestamps"]) == (
        "en",
        "cuda",
        True,
    )
    assert restored.session_root == sessions
    assert (sessions / "keep.json").exists()


def test_failed_or_cancelled_download_leaves_selection(model_controls, monkeypatch):
    controls = model_controls
    with monkeypatch.context() as patch:
        patch.setattr(model_manager, "urlopen", lambda *a, **kw: io.BytesIO(b"bad"))
        failed = finish_download(controls, "base")
    assert failed["download"]["state"] == "error" and failed["model"] is None
    assert finish_download(controls, "small")["model"] == "small"
    opened, release = threading.Event(), threading.Event()
    response = model_manager.urlopen

    def wait_for_cancel(url, **kwargs):
        opened.set()
        assert release.wait(5)
        return response(url, **kwargs)

    monkeypatch.setattr(model_manager, "urlopen", wait_for_cancel)
    controls.action(None, "download", {"model": "base"})
    assert opened.wait(5)
    controls.action(None, "cancel_download", {})
    release.set()
    controls.manager._thread.join(5)
    cancelled = controls.status({})
    assert cancelled["download"]["state"] == "cancelled"
    assert cancelled["model"] == "small"
    assert not (controls.root / "base").exists()


def test_external_folder_can_be_changed_and_cleared(model_controls, tmp_path):
    from types import SimpleNamespace

    controls = model_controls
    folders = [tmp_path / "first", tmp_path / "second"]
    for folder in folders:
        folder.mkdir()
        for name in model_manager.ModelManager.REQUIRED:
            (folder / name).write_bytes(b"{}")
    (folders[0] / "vocabulary.txt").write_text("token", encoding="utf-8")
    vocabulary = folders[1] / "vocabulary.json"
    vocabulary.write_text('["token"]', encoding="utf-8")
    paths = iter(folders)
    api = SimpleNamespace(
        _window=SimpleNamespace(create_file_dialog=lambda _: [next(paths)])
    )
    assert controls.action(api, "choose_external", {})["selected"]
    assert controls.status({})["model"] is None
    assert controls.action(api, "select_model", {"model": "external"})["ok"]
    assert TranscriptionControls(controls.preferences).status({})["model"] == "external"
    assert controls.action(api, "choose_external", {})["selected"]
    status = controls.status({})
    assert status["external"] == str(folders[1])
    assert (status["model"], status["model_error"]) == ("external", None)
    binary = folders[1] / "model.bin"
    binary.unlink()
    assert "model.bin" in controls.status({})["model_error"]
    binary.write_bytes(b"{}")
    assert controls.status({})["model_error"] is None
    vocabulary.unlink()
    assert "vocabulary" in controls.status({})["model_error"]
    vocabulary.write_text("{}", encoding="utf-8")
    assert controls.status({})["model_error"]
    vocabulary.write_text('["token"]', encoding="utf-8")
    folders[1].rename(tmp_path / "moved")
    assert "フォルダーが見つかりません" in controls.status({})["model_error"]
    with pytest.raises(ValueError, match="フォルダーが見つかりません"):
        controls.action(api, "select_model", {"model": "external"})
    assert controls.action(api, "clear_external", {})["ok"]
    restored = TranscriptionControls(controls.preferences).status({})
    assert restored["external"] is None and restored["model"] is None
    assert (tmp_path / "moved" / "model.bin").exists()
    assert (folders[0] / "model.bin").exists()


def test_model_changes_are_blocked_during_transcription(model_controls):
    controls = model_controls
    finish_download(controls, "small")
    finish_download(controls, "base")
    release = threading.Event()
    controls.session.thread = threading.Thread(target=release.wait, daemon=True)
    controls.session.thread.start()
    try:
        for action, data in (
            ("select_model", {"model": "base"}),
            ("delete", {"model": "small"}),
            ("clear_external", {}),
        ):
            with pytest.raises(ValueError, match="文字起こし"):
                controls.action(None, action, data)
    finally:
        release.set()
        controls.session.thread.join(5)
    assert controls.model == "small" and (controls.root / "small").exists()
