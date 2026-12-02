# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import hashlib
import io
import sys
import threading

import pytest

from pymic.transcription.model_manager import ModelManager
from pymic.paths import portable_path, resolve_path
from pymic.transcription import model_manager
from pymic.config.settings import SettingsManager


def test_portable_paths_follow_application_directory(tmp_path):
    old = tmp_path / "old"
    new = tmp_path / "new"
    assert portable_path(old / "models" / "small", old) == str(
        __import__("pathlib").Path("models") / "small"
    )
    assert (
        resolve_path(portable_path(old / "models" / "small", old), new)
        == new / "models" / "small"
    )
    assert resolve_path(tmp_path / "external", old) == tmp_path / "external"


def test_installer_keeps_settings_and_models_outside_executable_dir(
    tmp_path, monkeypatch
):
    installed = tmp_path / "installed"
    installed.mkdir()
    local_data = tmp_path / "local"
    data_dir = local_data / "Live Subtitle Generator"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(installed / "LiveSubtitleGenerator.exe"))
    monkeypatch.setenv("LOCALAPPDATA", str(local_data))
    assert resolve_path("models") == installed / "models"

    (installed / "installed.ini").touch()
    assert resolve_path("models") == data_dir / "models"
    assert SettingsManager().settings_path == data_dir / ".pymic_data" / "settings.json"
    assert resolve_path(tmp_path / "external") == tmp_path / "external"


def test_integrity_rejects_incomplete_and_corrupt_models(tmp_path):
    manager = ModelManager(tmp_path)
    manifest = {
        name: hashlib.sha256(name.encode()).hexdigest() for name in manager.REQUIRED
    }
    for name in manager.REQUIRED:
        (tmp_path / name).write_text(name)
    assert manager.verify(tmp_path, manifest)
    (tmp_path / "model.bin").write_text("corrupt")
    with pytest.raises(ValueError, match="integrity"):
        manager.verify(tmp_path, manifest)
    (tmp_path / "model.bin").unlink()
    with pytest.raises(ValueError, match="missing"):
        manager.verify(tmp_path, manifest)
    with pytest.raises(ValueError, match="manifest"):
        manager.verify(tmp_path, {})


@pytest.fixture
def model_files(monkeypatch):
    content = {
        "config.json": b"{}",
        "tokenizer.json": b"{}",
        "model.bin": b"speech-model",
    }
    manifest = {
        name: (len(data), hashlib.sha256(data).hexdigest())
        for name, data in content.items()
    }
    monkeypatch.setattr(model_manager, "CATALOG", {"base": ("revision", manifest)})
    return content


def test_download_failure_retry_and_delete(tmp_path, monkeypatch, model_files):
    def response(url, timeout):
        assert "/resolve/revision/" in url
        return io.BytesIO(model_files[url.rsplit("/", 1)[1]])

    manager = ModelManager(tmp_path / "models")
    monkeypatch.setattr(
        model_manager, "urlopen", lambda *args, **kwargs: io.BytesIO(b"!!")
    )
    manager.download("base")
    manager._thread.join(5)
    assert manager.status()["state"] == "error"
    assert list(manager.root.iterdir()) == []
    monkeypatch.setattr(model_manager, "urlopen", response)
    manager.download("base")
    manager._thread.join(5)
    progress = manager.status()
    assert progress["state"] == "complete" and progress["received"] == progress["total"]
    model = manager.verify_catalog("base")
    binary = model / "model.bin"
    binary.write_bytes(b"x" * binary.stat().st_size)
    with pytest.raises(ValueError, match="整合性"):
        manager.verify_catalog("base")
    unrelated = model / "keep.txt"
    unrelated.write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError, match="管理対象外"):
        manager.delete("base")
    assert binary.exists()
    unrelated.unlink()
    manager.delete("base")
    assert not model.exists()


def test_close_cancels_and_removes_partial(tmp_path, monkeypatch, model_files):
    manager = ModelManager(tmp_path / "models")
    opened = threading.Event()
    release = threading.Event()

    class Response(io.BytesIO):
        def read1(self, size):
            opened.set()
            assert release.wait(5)
            return super().read1(size)

    monkeypatch.setattr(
        model_manager, "urlopen", lambda *args, **kwargs: Response(b"{}")
    )
    manager.download("base")
    assert opened.wait(5)
    assert not manager.models()[0]["installed"]
    manager.cancel()
    release.set()
    manager.close()
    assert manager.status()["state"] == "cancelled"
    assert list(manager.root.iterdir()) == []


def test_unwritable_model_root_is_reported(tmp_path, model_files):
    root = tmp_path / "models"
    root.write_text("a file blocks the model directory", encoding="utf-8")
    manager = ModelManager(root)
    manager.download("base")
    manager._thread.join(5)
    assert manager.status()["state"] == "error"
    assert root.is_file()
