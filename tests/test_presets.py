# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import json

import pytest

from pymic.api import Api
from pymic.audio.pipeline import BypassPipeline
from pymic.config.presets import PresetManager


def test_legacy_settings_migrate_without_device_ids_and_apply_at_block_boundary(
    tmp_path,
):
    legacy = tmp_path / "settings.json"
    original = '{"gain_db": 5, "input_device": 7, "output_device": 11}'
    legacy.write_text(original, encoding="utf-8")
    manager = PresetManager(legacy)
    assert manager.list() == {"names": ["以前の設定"], "warning": None}

    api = Api()
    api._presets = manager
    api.selected_input, api.selected_output = 4, 8
    api._pipeline = BypassPipeline(settings={"gain_db": 0})
    assert api.preset("apply", {"selected": "以前の設定"})["ok"]
    assert api.get_selected_devices() == {"input": 4, "output": 8}
    assert api._pipeline.settings["gain_db"] == 0
    assert api._pipeline.snapshot()["gain_db"] == pytest.approx(5)
    assert api.preset("create", {"name": "通話"})["ok"]
    assert legacy.read_text(encoding="utf-8") == original
    assert PresetManager(legacy).list()["names"] == ["以前の設定", "通話"]


def test_named_presets_and_versioned_exchange(tmp_path):
    manager = PresetManager(tmp_path / "settings.json")
    assert manager.store(" Studio ", {"gain_db": 2}) == "Studio"
    with pytest.raises(ValueError, match="同じ名前"):
        manager.store("STUDIO", {"gain_db": 5})
    assert manager.edit("studio", "Copy", duplicate=True) == "Copy"
    assert manager.edit("copy", "Narration") == "Narration"
    manager.store("studio", {"gain_db": 8}, update=True)
    assert manager.get("Studio")["gain_db"] == 8
    assert manager.get("Narration")["gain_db"] == 2
    path = tmp_path / "export.json"
    manager.export_file("Narration", path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["schema_version"] == 1 and raw["name"] == "Narration"
    assert "input_device" not in raw["settings"]
    manager.edit("Narration")
    assert manager.import_file(path) == "Narration"
    assert manager.list()["names"] == ["Studio", "Narration"]

    old = tmp_path / "from-old.json"
    old.write_text('{"gain_db": 4, "input_device": 3}', encoding="utf-8")
    assert manager.import_file(old) == "from-old"
    assert manager.get("from-old")["gain_db"] == 4


@pytest.mark.parametrize(
    "settings",
    [
        {"gain_db": float("nan")},
        {"compressor": {"ratio": 0}},
        {"gate": {"enabled": "false"}},
    ],
)
def test_invalid_snapshot_does_not_change_existing_bank(tmp_path, settings):
    manager = PresetManager(tmp_path / "settings.json")
    manager.store("Studio", {"gain_db": 3})
    before = manager.path.read_bytes()
    with pytest.raises(ValueError, match="設定値"):
        manager.store("Studio", settings, update=True)
    assert manager.path.read_bytes() == before


def test_backup_recovery_and_unknown_import_version(tmp_path):
    manager = PresetManager(tmp_path / "settings.json")
    manager.store("first", {"gain_db": 3})
    manager.store("second", {"gain_db": 1})
    manager.path.write_text("{broken", encoding="utf-8")
    recovered = manager.list()
    assert recovered["names"] == ["first"]
    assert "バックアップ" in recovered["warning"]
    manager.store("third", {"gain_db": 2})
    assert manager.list() == {"names": ["first", "third"], "warning": None}

    future = tmp_path / "future.json"
    future.write_text('{"schema_version": 20}', encoding="utf-8")
    with pytest.raises(ValueError, match="未対応"):
        manager.import_file(future)
    assert manager.list()["names"] == ["first", "third"]
