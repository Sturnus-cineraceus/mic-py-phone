# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import threading
from functools import partial
import wave

import numpy as np
from pymic.api import Api
from pymic.transcription.engine import MockTranscriptionEngine
from pymic.transcription.worker import TranscriptSegment, TranscriptionWorker
from pymic.transcription.vad import UtteranceDetector
from pymic.session.controls import TranscriptionControls
from pymic.session.transcription import TranscriptionSession


CONFIG = dict(source="wav", model="external", language="ja", device="cpu")


def application(tmp_path, engine, monkeypatch):
    model = tmp_path / "local-model"
    model.mkdir()
    for name in ("config.json", "tokenizer.json", "model.bin"):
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
