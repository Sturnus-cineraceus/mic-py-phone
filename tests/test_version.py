# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import subprocess

import pytest

from pymic.version import read_version, make_build_info, git_info
from build_dist import distribution_name, windows_version_resource


def test_version_file_validation(tmp_path):
    path = tmp_path / "VERSION"
    with pytest.raises(FileNotFoundError):
        read_version(path)
    for value in ("01.2.3", "1.2", "1.2.3-01", "1.2.3!", ""):
        path.write_text(value, encoding="utf-8")
        with pytest.raises(ValueError):
            read_version(path)
    path.write_text("1.2.3-rc.1+build.2\n", encoding="utf-8")
    assert read_version(path) == "1.2.3-rc.1+build.2"


def test_git_build_info(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()

    git("init")
    git("config", "core.longpaths", "true")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    (tmp_path / "file").write_text("x")
    git("add", "file")
    git("commit", "-m", "test")
    commit, dirty, _ = git_info(tmp_path)
    assert commit == git("rev-parse", "HEAD") and dirty is False
    assert (
        make_build_info("1.2.3", {"package": "1"}, tmp_path)["build_type"]
        == "development"
    )
    git("tag", "v1.2.3")
    info = make_build_info("1.2.3", {"package": "1"}, tmp_path)
    assert info["build_type"] == "release" and info["versions"] == {"package": "1"}
    assert info["build_time_utc"].endswith("+00:00")
    (tmp_path / "untracked").write_text("x")
    assert make_build_info("1.2.3", root=tmp_path)["git_dirty"] is True
    assert make_build_info("1.2.3", root=tmp_path)["build_type"] == "development"


def test_distribution_and_resource():
    assert (
        distribution_name("1.2.3", "onedir")
        == "live-subtitle-generator-1.2.3-windows-x64.zip"
    )
    assert (
        distribution_name("1.2.3", "onefile")
        == "live-subtitle-generator-1.2.3-portable.exe"
    )
    resource = windows_version_resource("1.2.3", "LiveSubtitleGenerator.exe")
    assert "(1, 2, 3, 0)" in resource and "1.2.3.0" in resource
    assert "ProductVersion" in resource and "LiveSubtitleGenerator.exe" in resource
    with pytest.raises(ValueError):
        windows_version_resource("65536.0.0", "LiveSubtitleGenerator.exe")


def test_api_and_session(tmp_path):
    from pymic.api import Api
    from pymic.session.diagnostics import DiagnosticSession, load_session

    info = Api.get_build_info(None)
    session = DiagnosticSession(tmp_path, {})
    session.close("complete")
    manifest = load_session(session.path)
    for key in ("application_version", "git_commit", "git_dirty", "build_type"):
        assert manifest[key] == info[key]
    old = tmp_path / "old"
    old.mkdir()
    raw = json.dumps(
        {
            "schema": 1,
            "state": "complete",
            "application_version": "0+abcdef",
            "audio": [],
        }
    )
    (old / "session.json").write_text(raw, encoding="utf-8")
    assert load_session(old)["application_version"] == "0+abcdef"
    assert (old / "session.json").read_text(encoding="utf-8") == raw


def test_frozen_version_and_build_info(tmp_path, monkeypatch):
    import sys
    from pymic.version import get_build_info

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    (tmp_path / "VERSION").write_text("1.2.3", encoding="utf-8")
    info = {
        "application_version": "1.2.3",
        "git_commit": "abc",
        "build_type": "development",
    }
    (tmp_path / "build-info.json").write_text(json.dumps(info), encoding="utf-8")
    assert get_build_info() == info
    (tmp_path / "VERSION").write_text("1.2.4", encoding="utf-8")
    with pytest.raises(ValueError, match="disagree"):
        get_build_info()
