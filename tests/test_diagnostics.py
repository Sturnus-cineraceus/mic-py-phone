# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import threading
from functools import partial

import numpy as np
import pytest

from pymic.audio.sources import TestSignalSource
from pymic.session.diagnostics import (
    DiagnosticSession,
    events,
    load_session,
    read_interval,
)
from pymic.transcription.engine import MockTranscriptionEngine
from pymic.transcription.worker import TranscriptionWorker
from pymic.transcription.vad import UtteranceDetector
from pymic.session.transcription import TranscriptionSession
from build_tools.session_tools import evaluate, replay


def record(tmp_path, kind="sine", engine=None):
    session = TranscriptionSession(
        lambda *_: engine or MockTranscriptionEngine(),
        partial(
            TranscriptionWorker,
            detector_factory=lambda: UtteranceDetector(lambda x: bool(np.any(x))),
        ),
    )
    session.start(
        TestSignalSource(kind, 1.07, samplerate=48000, blocksize=480),
        lambda: "mock",
        "ja",
        "cpu",
        {},
        recording=dict(
            root=tmp_path,
            metadata=dict(model_path="mock", device="cpu", language="ja", settings={}),
        ),
    )
    session.thread.join(10)
    assert not session.active
    assert session.error is None
    assert not session.diagnostics.error
    assert session.diagnostics.dropped == 0
    return session


def test_lossless_routes_and_utterance_roundtrip(tmp_path):
    session = record(tmp_path)
    path = session.diagnostics.path
    manifest = load_session(path)
    assert manifest["state"] == "stopped"
    rate, raw, covered = read_interval(path, "raw", 0, 1.07)
    expected = np.concatenate(
        [
            f.samples
            for f in TestSignalSource(
                "sine", 1.07, samplerate=48000, blocksize=480
            ).frames()
        ]
    )
    np.testing.assert_array_equal(raw, expected)
    assert covered == [[0, len(raw)]]
    rows = list(events(path))
    utterance = next(e for e in rows if e["kind"] == "utterance")
    start = utterance["asr_start_sample"] / 16000
    end = start + utterance["samples"] / 16000
    _, asr, _ = read_interval(path, "asr", start, end)
    _, exact, _ = read_interval(path, utterance["utterance_id"], 0, end - start)
    np.testing.assert_array_equal(asr, exact)
    assert (
        "utterance_id"
        in json.loads((path / "transcript.json").read_text(encoding="utf-8"))[0]
    )
    assert session.transcript("txt", True).startswith("[00:00:00.000 - ")
    assert any(e["kind"] == "vad_frame" for e in rows)
    assert any(e["kind"] == "audio_level" for e in rows)
    assert rate == 48000


def test_silence_and_empty_engine_are_recorded(tmp_path):
    silent = record(tmp_path, "silence")
    assert not silent.status(0)["segments"]
    assert (
        sum(
            e["samples"]
            for e in load_session(silent.diagnostics.path)["audio"]
            if e["route"] == "asr"
        )
        == 17120
    )

    class Empty(MockTranscriptionEngine):
        def transcribe(self, *args):
            return []

    session = record(tmp_path, engine=Empty())
    assert any(
        e["kind"] == "recognition" and e["returned_segments"] == 0
        for e in events(session.diagnostics.path)
    )


def test_gap_and_writer_failure_do_not_stop_recognition(tmp_path, monkeypatch):
    diag = DiagnosticSession(tmp_path, {})
    worker = TranscriptionWorker(
        MockTranscriptionEngine,
        16000,
        diagnostics=diag,
        detector_factory=lambda: UtteranceDetector(lambda _: True),
    )
    worker.start()
    worker.submit(np.ones(480, np.float32), position=0)
    worker.submit(np.ones(480, np.float32), position=16000)
    worker.stop(5)
    diag.close("stopped")
    assert [(s.start, s.end) for s in worker.results] == [(0, 0.03), (1, 1.03)]
    assert any(
        e["kind"] == "input_gap" and e["missing_samples"] == 15520
        for e in events(diag.path)
    )
    _, samples, covered = read_interval(diag.path, "asr", 0, 1.03)
    assert covered == [[0, 480], [16000, 16480]]
    assert np.all(samples[480:16000] == 0)

    def bad(*args):
        raise OSError("disk full")

    monkeypatch.setattr(DiagnosticSession, "_write_audio", bad)
    session = record_failed(tmp_path)
    assert session.error is None
    assert session.diagnostics.error == "disk full"
    assert session.status(0)["segments"]


def record_failed(tmp_path):
    session = TranscriptionSession(
        lambda *_: MockTranscriptionEngine(),
        partial(
            TranscriptionWorker,
            detector_factory=lambda: UtteranceDetector(lambda _: True),
        ),
    )
    session.start(
        TestSignalSource("sine", 0.1),
        lambda: "mock",
        "ja",
        "cpu",
        {},
        recording=dict(root=tmp_path, metadata={}),
    )
    session.thread.join(5)
    assert not session.active
    return session


def test_bounded_recording_queue_and_path_validation(tmp_path):
    diag = DiagnosticSession(tmp_path, {}, max_bytes=32)
    assert not diag.audio("raw", np.ones(100, np.float32), 16000, 0)
    diag.close("stopped")
    assert load_session(diag.path)["state"] == "recording_error"
    assert diag.dropped == 1
    with pytest.raises(ValueError):
        read_interval(diag.path, "raw", 0, 61)


def test_replay_all_stages_and_reference_evaluation(tmp_path):
    session = record(tmp_path)
    path = session.diagnostics.path
    original = (path / "recognition.jsonl").read_bytes()
    for stage in ("raw", "asr", "engine"):
        dest = replay(
            path,
            tmp_path / "replays",
            stage,
            engine_factory=lambda *_: MockTranscriptionEngine(),
        )
        assert dest != path
        assert load_session(dest)["state"] == "stopped"
        assert list(events(dest))
    assert (path / "recognition.jsonl").read_bytes() == original
    metrics = evaluate(path)
    assert "cer" not in metrics and "nonspeech_recognitions" not in metrics
    truth = dict(
        schema=1,
        session_id=load_session(path)["id"],
        complete=True,
        speech=[dict(start=0, end=1.07, text="テスト")],
    )
    assert evaluate(path, truth)["cer"] == 0
    assert evaluate(path, truth)["missed_speech"] == 0
    with pytest.raises(ValueError):
        evaluate(path, dict(truth, session_id="wrong"))


def test_interrupted_session_recovers_all_indexed_audio_without_rewrite(tmp_path):
    diag = DiagnosticSession(tmp_path, {})
    signal = np.linspace(-0.5, 0.5, 16000, dtype=np.float32)
    diag.audio("asr", signal, 16000, 0)
    diag.close("stopped")
    manifest = load_session(diag.path)
    manifest["state"] = "incomplete"
    manifest["audio"] = []
    original = json.dumps(manifest).encode("utf-8")
    (diag.path / "session.json").write_bytes(original)
    recovered = load_session(diag.path)
    assert recovered["recovered_read_only"]
    assert recovered["audio"][0]["samples"] == 16000
    assert (diag.path / "session.json").read_bytes() == original
    _, actual, _ = read_interval(diag.path, "asr", 0, 1)
    np.testing.assert_array_equal(actual[:, 0], signal)


def test_recognition_error_is_linked_and_recording_can_be_disabled(tmp_path):
    class Broken(MockTranscriptionEngine):
        def transcribe(self, *args):
            raise RuntimeError("engine failed")

    session = TranscriptionSession(
        lambda *_: Broken(),
        partial(
            TranscriptionWorker,
            detector_factory=lambda: UtteranceDetector(lambda _: True),
        ),
    )
    session.start(
        TestSignalSource("sine", 0.1),
        lambda: "mock",
        "ja",
        "cpu",
        {},
        recording=dict(root=tmp_path, metadata={}, detailed=False),
    )
    session.thread.join(5)
    assert session.error == "engine failed"
    rows = list(events(session.diagnostics.path))
    assert any(
        e["kind"] == "recognition_error" and e["utterance_id"] == "u00000001"
        for e in rows
    )
    assert not any(e["kind"] in ("vad_frame", "audio_level", "input") for e in rows)
    assert any(e["kind"] == "source" for e in rows)


def test_recording_queue_saturation_never_waits_for_slow_disk(tmp_path, monkeypatch):
    import time

    entered = threading.Event()
    release = threading.Event()
    original = DiagnosticSession._write_audio

    def stalled(self, *args):
        entered.set()
        assert release.wait(5)
        original(self, *args)

    monkeypatch.setattr(DiagnosticSession, "_write_audio", stalled)
    diag = DiagnosticSession(tmp_path, {}, max_bytes=4096)
    assert diag.audio("asr", np.ones(512, np.float32), 16000, 0)
    assert entered.wait(5)
    before = time.perf_counter()
    for index in range(50):
        diag.audio("asr", np.ones(512, np.float32), 16000, 512 * (index + 1))
    elapsed = time.perf_counter() - before
    release.set()
    diag.close("stopped")
    assert elapsed < 0.2
    assert diag.dropped > 0
    assert load_session(diag.path)["state"] == "recording_error"


def test_frozen_runtime_versions_use_build_manifest(tmp_path, monkeypatch):
    import sys
    from importlib.metadata import PackageNotFoundError
    from pymic.session.diagnostics import package_version

    def unavailable(name):
        raise PackageNotFoundError(name)

    monkeypatch.setattr(
        "pymic.session.diagnostics.package_metadata.version", unavailable
    )
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    (tmp_path / "build-info.json").write_text(
        json.dumps({"versions": {"scipy": "1.17.1"}}), encoding="utf-8"
    )
    assert package_version("scipy") == "1.17.1"
    assert package_version("missing") is None


@pytest.mark.parametrize("component", ["source", "pipeline", "worker"])
def test_cleanup_failure_still_finalizes(tmp_path, monkeypatch, component, caplog):
    from pymic.audio.pipeline import BypassPipeline
    from pymic.audio.sources import TestSignalSource

    target = {
        "source": TestSignalSource,
        "pipeline": BypassPipeline,
        "worker": TranscriptionWorker,
    }[component]
    original = target.stop

    def broken(self, *args, **kwargs):
        original(self, *args, **kwargs)
        raise RuntimeError(component + " stop failed")

    monkeypatch.setattr(target, "stop", broken)
    session = record_failed(tmp_path)
    assert component + " stop failed" in session.error
    assert component + " stop failed" in caplog.text
    assert load_session(session.diagnostics.path)["state"] == "error"
    assert (session.diagnostics.path / "transcript.json").is_file()
    assert session.status(0)["segments"]


def test_diagnostic_close_is_idempotent_and_concurrent(tmp_path):
    diag = DiagnosticSession(tmp_path, {})
    diag.emit("result", segment=dict(start=0, end=1, text="hello"))
    threads = [threading.Thread(target=diag.close, args=("stopped",)) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
        assert not thread.is_alive()
    assert load_session(diag.path)["state"] == "stopped"
    assert (
        len(json.loads((diag.path / "transcript.json").read_text(encoding="utf-8")))
        == 1
    )


def test_export_and_manifest_failures_are_independent(tmp_path, monkeypatch, caplog):
    import pymic.session.diagnostics as module

    diag = DiagnosticSession(tmp_path, {})
    diag.emit("result", segment=dict(start=0, end=1, text="hello"))
    original = module.write_json_atomic

    def bad_manifest(*args, **kwargs):
        raise OSError("manifest failed")

    monkeypatch.setattr(module, "write_json_atomic", bad_manifest)
    diag.close("stopped")
    assert diag.error == "manifest failed"
    assert "manifest failed" in caplog.text
    assert (
        json.loads((diag.path / "transcript.json").read_text(encoding="utf-8"))[0][
            "text"
        ]
        == "hello"
    )
    monkeypatch.setattr(module, "write_json_atomic", original)

    diag = DiagnosticSession(tmp_path, {})

    def bad_export(*args):
        raise OSError("export failed")

    monkeypatch.setattr(module, "export_transcripts", bad_export)
    diag.close("stopped")
    assert load_session(diag.path)["state"] == "recording_error"
    assert diag.error == "export failed"


def test_cancel_finalizes_recording(tmp_path):
    entered = threading.Event()
    release = threading.Event()

    class WaitingSource(TestSignalSource):
        def frames(self):
            yield next(super().frames())
            entered.set()
            release.wait(5)

    session = TranscriptionSession(
        lambda *_: MockTranscriptionEngine(),
        partial(
            TranscriptionWorker,
            detector_factory=lambda: UtteranceDetector(lambda _: True),
        ),
    )
    session.start(
        WaitingSource("sine", 0.1),
        lambda: "mock",
        "ja",
        "cpu",
        {},
        recording=dict(root=tmp_path, metadata={}),
    )
    assert entered.wait(5)
    session.stop(cancel=True)
    release.set()
    session.thread.join(5)
    assert not session.active
    assert load_session(session.diagnostics.path)["state"] == "cancelled"
    assert (session.diagnostics.path / "transcript.json").is_file()


def test_input_failure_and_application_close_finalize(tmp_path):
    class BrokenSource(TestSignalSource):
        def frames(self):
            yield next(super().frames())
            raise OSError("input failed")

    session = TranscriptionSession(
        lambda *_: MockTranscriptionEngine(),
        partial(
            TranscriptionWorker,
            detector_factory=lambda: UtteranceDetector(lambda _: True),
        ),
    )
    session.start(
        BrokenSource("sine", 0.1),
        lambda: "mock",
        "ja",
        "cpu",
        {},
        recording=dict(root=tmp_path, metadata={}),
    )
    session.thread.join(5)
    assert session.error == "input failed"
    assert load_session(session.diagnostics.path)["state"] == "error"
    assert (session.diagnostics.path / "transcript.json").exists()

    entered = threading.Event()

    class StoppableSource(TestSignalSource):
        def frames(self):
            yield next(super().frames())
            entered.set()
            self._stop.wait(5)

    session.start(
        StoppableSource("sine", 0.1),
        lambda: "mock",
        "ja",
        "cpu",
        {},
        recording=dict(root=tmp_path, metadata={}),
    )
    assert entered.wait(5)
    session.close()
    assert load_session(session.diagnostics.path)["state"] == "cancelled"


def test_audio_write_failure_keeps_journal_and_reports_status(
    tmp_path, monkeypatch, caplog
):
    def bad(*args):
        raise OSError("disk full")

    monkeypatch.setattr(DiagnosticSession, "_write_audio", bad)
    session = record_failed(tmp_path)
    assert session.status(0)["recording_error"] == "disk full"
    assert load_session(session.diagnostics.path)["state"] == "recording_error"
    assert any(e["kind"] == "result" for e in events(session.diagnostics.path))
    assert json.loads(
        (session.diagnostics.path / "transcript.json").read_text(encoding="utf-8")
    )
    assert "disk full" in caplog.text
