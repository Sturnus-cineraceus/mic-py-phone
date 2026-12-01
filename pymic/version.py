# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from .paths import RESOURCE_ROOT

ROOT = RESOURCE_ROOT.resolve()
SEMVER = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-((?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)(?:\.(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*))*))?(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?\Z"
)


def read_version(path=None):
    path = (
        Path(path)
        if path is not None
        else (Path(sys._MEIPASS) if getattr(sys, "frozen", False) else ROOT) / "VERSION"
    )
    value = path.read_text(encoding="utf-8").strip()
    if not SEMVER.fullmatch(value):
        raise ValueError(f"Invalid SemVer in {path}: {value!r}")
    return value


def git_info(root=ROOT):
    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=root, text=True, stderr=subprocess.DEVNULL, timeout=5
        ).strip()

    try:
        commit = git("rev-parse", "HEAD")
        dirty = bool(git("status", "--porcelain", "--untracked-files=normal"))
        tags = git("tag", "--points-at", "HEAD").splitlines()
        return commit, dirty, tags
    except (OSError, subprocess.SubprocessError):
        return None, None, []


def make_build_info(version, versions=None, root=ROOT):
    if not SEMVER.fullmatch(version):
        raise ValueError(f"Invalid SemVer: {version!r}")
    commit, dirty, tags = git_info(root)
    return dict(
        application_version=version,
        git_commit=commit,
        git_dirty=dirty,
        build_type="release"
        if commit and dirty is False and f"v{version}" in tags
        else "development",
        build_time_utc=datetime.now(timezone.utc).isoformat(),
        versions=versions or {},
    )


def get_build_info():
    version = read_version()
    if getattr(sys, "frozen", False):
        try:
            info = json.loads(
                (Path(sys._MEIPASS) / "build-info.json").read_text(encoding="utf-8")
            )
            if info.get("application_version") != version:
                raise ValueError("VERSION and build-info.json disagree")
            return info
        except (OSError, ValueError) as exc:
            raise ValueError(f"Invalid build information: {exc}") from exc
    return make_build_info(version)
