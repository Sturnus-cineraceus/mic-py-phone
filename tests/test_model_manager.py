import hashlib

import pytest

from pymic.model_manager import ModelManager, portable_path, resolve_path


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
