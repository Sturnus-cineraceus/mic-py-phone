# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Compatibility imports for transcription.model_manager."""

from .transcription.model_manager import CATALOG, DownloadCancelled, ModelManager
from .paths import application_directory, portable_path, resolve_path

__all__ = [
    "CATALOG",
    "DownloadCancelled",
    "ModelManager",
    "application_directory",
    "portable_path",
    "resolve_path",
]
