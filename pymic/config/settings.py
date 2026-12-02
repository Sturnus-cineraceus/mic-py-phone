# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Settings persistence module for pymic.

Saves and loads user settings as JSON to/from the platform-appropriate
user data directory (e.g. %APPDATA%\\pymic on Windows) using appdirs.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from ..paths import RESOURCE_ROOT, application_directory

try:
    from appdirs import user_data_dir
except ImportError:  # pragma: no cover – appdirs not installed

    def user_data_dir(appname: str, appauthor: str) -> str:  # type: ignore[misc]
        """Minimal fallback: use a .pymic_data directory beside the package."""
        return str(RESOURCE_ROOT / ".pymic_data")


APP_NAME = "pymic"
APP_AUTHOR = "pymic"
SETTINGS_FILENAME = "settings.json"

# Default values mirror the defaults in Api.__init__
DEFAULT_SETTINGS: dict = {
    "recording": {"format": "wav", "directory": ""},
    "voice": {"enabled": False, "pitch": 0.0, "formant": 0.0, "wet": 100.0},
    "gain_db": 0.0,
    "input_device": None,
    "output_device": None,
    "gate": {
        "enabled": False,
        "threshold_db": -40.0,
        "attack_ms": 10.0,
        "release_ms": 100.0,
    },
    "hpf": {
        "enabled": False,
        "cutoff_hz": 80.0,
    },
    "nr": {
        "enabled": False,
        "strength": 0.9,
    },
    "compressor": {
        "enabled": False,
        "threshold_db": -24.0,
        "ratio": 4.0,
        "attack_ms": 10.0,
        "release_ms": 120.0,
        "makeup_db": 0.0,
    },
    "dehiss": {
        "enabled": True,
        "strength": 0.65,
        "threshold_db": -58.0,
        "lpf_hz": 9000.0,
    },
}


def write_json_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", suffix=".part", dir=path.parent, delete=False
        ) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class SettingsManager:
    """Persist and restore user settings to/from a JSON file.

    Source runs use the platform's user data directory. Frozen builds use
    the same data directory as the other application settings.

    Example path on Windows::

        C:\\Users\\<user>\\AppData\\Roaming\\pymic\\settings.json
    """

    def __init__(self) -> None:
        self._settings_path = (
            application_directory() / ".pymic_data" / SETTINGS_FILENAME
            if getattr(sys, "frozen", False)
            else Path(user_data_dir(APP_NAME, APP_AUTHOR)) / SETTINGS_FILENAME
        )

    @property
    def settings_path(self) -> Path:
        """Return the absolute path to the settings file."""
        return self._settings_path

    def load(self) -> dict:
        """Load settings from disk.

        Returns the stored settings dict, or a copy of
        :data:`DEFAULT_SETTINGS` when the file does not exist or cannot
        be parsed.
        """
        if not self._settings_path.exists():
            from copy import deepcopy

            return deepcopy(DEFAULT_SETTINGS)
        try:
            with open(self._settings_path, encoding="utf-8") as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                raise ValueError("settings must be an object")
            return data
        except (OSError, ValueError):
            from copy import deepcopy
            import logging

            logging.getLogger(__name__).exception(
                "Failed to load settings; using defaults for this session"
            )
            return deepcopy(DEFAULT_SETTINGS)

    def save(self, settings: dict) -> None:
        """Write *settings* to disk as formatted JSON (indent=2).

        Creates parent directories as needed.  Overwrites any existing
        settings file.

        Args:
            settings: Mapping of setting key → value to persist.

        Raises:
            OSError: If the file cannot be written.
        """
        write_json_atomic(self._settings_path, settings)
        import logging

        logging.getLogger(__name__).info(
            "Saved settings to %s", str(self._settings_path)
        )

    def reset_defaults(self) -> dict:
        """Return a fresh copy of the default settings dict."""
        import copy

        return copy.deepcopy(DEFAULT_SETTINGS)
