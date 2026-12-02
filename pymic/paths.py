# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Locations of bundled resources and writable application data."""

import os
import sys
from pathlib import Path

RESOURCE_ROOT = Path(__file__).parent.parent


def application_directory():
    if getattr(sys, "frozen", False):
        executable_dir = Path(sys.executable).resolve().parent
        if (executable_dir / "installed.ini").is_file():
            return Path(os.environ["LOCALAPPDATA"]) / "Live Subtitle Generator"
        return executable_dir
    return RESOURCE_ROOT.resolve()


def portable_path(path, base=None):
    base = Path(base or application_directory()).resolve()
    path = Path(path).resolve()
    try:
        return str(path.relative_to(base))
    except ValueError:
        return str(path)


def resolve_path(path, base=None):
    base = Path(base or application_directory()).resolve()
    path = Path(path)
    return (base / path).resolve() if not path.is_absolute() else path.resolve()
