# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Versioned, portable snapshots of audio processing settings."""

import json
import math
import threading
from pathlib import Path

from .settings import DEFAULT_SETTINGS, write_json_atomic


SCHEMA_VERSION = 1
_RANGES = {
    "pitch": (-12, 12),
    "formant": (-50, 50),
    "wet": (0, 100),
    "gain_db": (-120, 60),
    "threshold_db": (-120, 0),
    "attack_ms": (0.01, 10000),
    "release_ms": (0.01, 10000),
    "cutoff_hz": (1, 24000),
    "lpf_hz": (1, 24000),
    "ratio": (1, 100),
    "makeup_db": (-60, 60),
    "strength": (0, 1),
}


def _name(value):
    if not isinstance(value, str):
        raise ValueError("プリセット名を入力してください")
    value = value.strip()
    if not value or len(value) > 80 or not value.isprintable():
        raise ValueError("プリセット名は 1〜80 文字で入力してください")
    return value


def _value(key, value, label):
    if key == "enabled":
        if type(value) is bool:
            return value
    elif type(value) in (int, float):
        low, high = _RANGES[key]
        if low <= value <= high and math.isfinite(value):
            return float(value)
    raise ValueError(f"設定値が範囲外または形式不正です ({label})")


def voice_settings(value):
    default = DEFAULT_SETTINGS["voice"]
    if not isinstance(value, dict) or value.keys() - default.keys():
        raise ValueError("ボイスチェンジャーの設定が不正です")
    return {k: _value(k, value.get(k, v), f"voice.{k}") for k, v in default.items()}


def dsp_snapshot(data):
    if not isinstance(data, dict):
        raise ValueError("設定は JSON オブジェクトで指定してください")
    if not (
        data.keys() & (DEFAULT_SETTINGS.keys() - {"input_device", "output_device"})
    ):
        raise ValueError("音声処理の設定がありません")
    snapshot = {}
    for key, default in DEFAULT_SETTINGS.items():
        if key in ("input_device", "output_device"):
            continue
        value = data.get(key, default)
        if key == "voice":
            snapshot[key] = voice_settings(value)
            continue
        if not isinstance(default, dict):
            snapshot[key] = _value(key, value, key)
            continue
        if not isinstance(value, dict):
            raise ValueError(f"設定の形式が不正です ({key})")
        snapshot[key] = {
            field: _value(field, value.get(field, fallback), f"{key}.{field}")
            for field, fallback in default.items()
        }
    return snapshot


def _read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _versioned(data):
    if not isinstance(data, dict) or type(data.get("schema_version")) is not int:
        raise ValueError("プリセットの形式が不正です")
    if data["schema_version"] != SCHEMA_VERSION:
        raise ValueError("未対応のプリセットバージョンです")


class PresetManager:
    def __init__(self, settings_path):
        self.legacy = Path(settings_path)
        self.path = self.legacy.with_name("presets.json")
        self.backup = self.path.with_name("presets.backup.json")
        self.lock = threading.RLock()

    def _read_bank(self, path):
        data = _read(path)
        _versioned(data)
        entries = data.get("presets")
        if not isinstance(entries, list):
            raise ValueError("プリセット一覧が不正です")
        profiles = {}
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError("プリセットの形式が不正です")
            name = _name(entry.get("name"))
            if name.casefold() in profiles:
                raise ValueError("プリセット名が重複しています")
            profiles[name.casefold()] = (name, dsp_snapshot(entry.get("settings")))
        return profiles

    def _load(self):
        warning = None
        try:
            return self._read_bank(self.path), warning, True
        except FileNotFoundError:
            pass
        except (ValueError, OSError) as exc:
            warning = f"プリセットファイルを読み込めませんでした ({exc})"
        try:
            return (
                self._read_bank(self.backup),
                "バックアップからプリセットを読み込みました",
                False,
            )
        except FileNotFoundError:
            pass
        except (ValueError, OSError) as exc:
            warning = f"プリセットのバックアップを読み込めませんでした ({exc})"
        try:
            name = "以前の設定"
            return (
                {name.casefold(): (name, dsp_snapshot(_read(self.legacy)))},
                warning,
                False,
            )
        except (ValueError, OSError):
            return {}, warning, False

    @staticmethod
    def _bank(profiles):
        return {
            "schema_version": SCHEMA_VERSION,
            "presets": [
                {"name": name, "settings": settings}
                for name, settings in profiles.values()
            ],
        }

    def _save(self, profiles, previous, valid):
        if valid:
            write_json_atomic(self.backup, self._bank(previous))
        write_json_atomic(self.path, self._bank(profiles))

    def list(self):
        with self.lock:
            profiles, warning, _ = self._load()
            return {
                "names": [entry[0] for entry in profiles.values()],
                "warning": warning,
            }

    def get(self, name):
        with self.lock:
            profiles, _, _ = self._load()
            return self._entry(profiles, name)[1]

    @staticmethod
    def _entry(profiles, name):
        try:
            return profiles[_name(name).casefold()]
        except KeyError as exc:
            raise ValueError("プリセットを選択してください") from exc

    def store(self, name, settings, *, update=False):
        with self.lock:
            profiles, _, valid = self._load()
            name = _name(name)
            key = name.casefold()
            if update:
                name = self._entry(profiles, name)[0]
            elif key in profiles:
                raise ValueError("同じ名前のプリセットがあります")
            self._save(
                {**profiles, key: (name, dsp_snapshot(settings))}, profiles, valid
            )
            return name

    def edit(self, current, new_name=None, *, duplicate=False):
        with self.lock:
            previous, _, valid = self._load()
            name, settings = self._entry(previous, current)
            profiles = previous.copy()
            if not duplicate:
                del profiles[name.casefold()]
            if new_name is not None:
                new_name = _name(new_name)
                if new_name.casefold() in profiles:
                    raise ValueError("同じ名前のプリセットがあります")
                profiles[new_name.casefold()] = (new_name, settings)
            self._save(profiles, previous, valid)
            return new_name

    def import_file(self, path):
        data = _read(path)
        if isinstance(data, dict) and "schema_version" not in data:
            return self.store(path.stem, data)
        _versioned(data)
        return self.store(data.get("name"), data.get("settings"))

    def export_file(self, name, path):
        with self.lock:
            if path.resolve() in {
                file.resolve() for file in (self.path, self.backup, self.legacy)
            }:
                raise ValueError("アプリの設定ファイルと異なる場所を選択してください")
            profiles, _, _ = self._load()
            name, settings = self._entry(profiles, name)
            write_json_atomic(
                path,
                {"schema_version": SCHEMA_VERSION, "name": name, "settings": settings},
            )
