# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import pytest

from importlib import metadata
from pathlib import PurePosixPath

from build_dist import (
    audit_names,
    bundled_distributions,
    collect_notices,
    keep_release_file,
    numpy_runtime_alias,
)
from pymic.about import package_notice_files


def test_packaging_audits_both_model_types_and_required_runtime():
    files = [
        "_internal/pymic_voice.dll",
        "licenses/Stretch-LICENSE.txt",
        "licenses/Linear-LICENSE.txt",
        "web/js/voice.js",
        "web/index.html",
        "web/subtitle/subtitle.html",
        "web/subtitle/subtitle.css",
        "web/subtitle/subtitle.js",
        "_internal/av.libs/avcodec-test.dll",
        "_internal/licenses/av-native/SOURCES.txt",
        "_internal/licenses/av-native/DLL-SHA256.txt",
        "licenses/live-subtitle-generator-LICENSE.txt",
        "licenses/THIRD-PARTY.txt",
        "licenses/Python-LICENSE.txt",
        "_internal/VERSION",
        "_internal/CHANGELOG.md",
        "_internal/build-info.json",
        "_internal/web/js/about.js",
    ]
    audit_names(files, asr=False)
    with pytest.raises(RuntimeError, match="live-subtitle-generator-license.txt"):
        audit_names(
            [f for f in files if "live-subtitle-generator-LICENSE" not in f], asr=False
        )
    with pytest.raises(RuntimeError, match="changelog.md"):
        audit_names([f for f in files if not f.endswith("CHANGELOG.md")], asr=False)
    with pytest.raises(RuntimeError, match="CTranslate2"):
        audit_names(files, asr=True)
    asr_files = [
        *files,
        "ctranslate2/_ext.pyd",
        "licenses/onnxruntime/LICENSE",
        "_internal/licenses/onnxruntime/ThirdPartyNotices.txt",
    ]
    silero = "faster_whisper/assets/silero_vad_v6.onnx"
    with pytest.raises(RuntimeError, match="Silero VAD asset"):
        audit_names(asr_files, asr=True)
    audit_names([*asr_files, f"_internal/{silero}"], asr=True)
    audit_names([*asr_files, silero], asr=True)
    with pytest.raises(RuntimeError, match="WebView2 SDK notice"):
        audit_names([*files, "webview/lib/Microsoft.Web.WebView2.Core.dll"], asr=False)
    with pytest.raises(RuntimeError, match="PyAV notice"):
        audit_names([f for f in files if not f.endswith("SOURCES.txt")], asr=False)
    with pytest.raises(RuntimeError, match="ONNX Runtime notice"):
        audit_names([*asr_files[:-1], silero], asr=True)
    for forbidden in (
        "models/small/model.bin",
        "faster_whisper/assets/silero.onnx",
        silero,
        "inputs/user.wav",
        "inputs/user.mp3",
        "_internal/ffmpeg.exe",
        "licenses/av/licenses/__pycache__/AUTHORS.cpython-314.pyc",
    ):
        with pytest.raises(RuntimeError, match=forbidden.lower()):
            audit_names([*files, forbidden], asr=False)

    release_files = [
        *files,
        "_internal/_sounddevice_data/portaudio-binaries/libportaudio64bit.dll",
        "_internal/licenses/portaudio/LICENSE.txt",
        "_internal/licenses/portaudio/SOURCES.txt",
        "_internal/licenses/portaudio/DLL-SHA256.txt",
    ]
    audit_names(release_files, asr=False, distribution=True)
    for excluded in (
        "libportaudio64bit-asio.dll",
        "libportaudio.dylib",
        "cudnn64_9.dll",
        "cublas64_12.dll",
        "ctranslate2/libiomp5md.dll",
        "numpy.libs/msvcp140-filename.dll",
        "_internal/api-ms-win-crt-runtime-l1-1-0.dll",
        "_internal/vcruntime140_1.dll",
    ):
        assert not keep_release_file((excluded, "", "DATA"))
        with pytest.raises(RuntimeError, match=excluded):
            audit_names([*release_files, excluded], asr=False, distribution=True)
    assert keep_release_file(("folder\\libportaudio64bit.dll", "", "BINARY"))


def test_numpy_alias_is_read_from_wheel_record(monkeypatch):
    name = "msvcp140-" + "a" * 32 + ".dll"
    files = [PurePosixPath("numpy.libs", name), PurePosixPath("numpy/__init__.py")]
    monkeypatch.setattr("build_dist.metadata.files", lambda package: files)
    assert numpy_runtime_alias() == name
    files.pop(0)
    assert numpy_runtime_alias() == ""
    files.append(PurePosixPath("numpy.libs/msvcp140_1.dll"))
    with pytest.raises(RuntimeError, match="MSVC requirements"):
        numpy_runtime_alias()


def test_notices_use_analyzed_files_and_skip_metadata_only_packages(
    tmp_path, monkeypatch
):
    for name in ("selected", "metadata_only", "unused"):
        (tmp_path / f"{name}.py").touch()
        info = tmp_path / f"{name}-1.0.dist-info"
        info.mkdir()
        (info / "METADATA").write_text(
            f"Name: {name}\nVersion: 1.0\nLicense-Expression: MIT\n", encoding="utf-8"
        )
        (info / "RECORD").write_text(
            f"{name}.py,,\n{info.name}/METADATA,,\n{info.name}/LICENSE,,\n",
            encoding="utf-8",
        )
        (info / "LICENSE").write_text(f"{name} MIT notice", encoding="utf-8")

    packages = list(metadata.distributions(path=[str(tmp_path)]))
    monkeypatch.setattr("build_dist.metadata.distributions", lambda: packages)
    selected = bundled_distributions(
        [
            ("selected", str(tmp_path / "selected.py"), "PYMODULE"),
            (
                "metadata_only-1.0.dist-info/METADATA",
                str(tmp_path / "metadata_only-1.0.dist-info/METADATA"),
                "DATA",
            ),
        ]
    )
    assert [package.metadata["Name"] for package in selected] == ["selected"]

    python = tmp_path / "Python-LICENSE.txt"
    python.write_text("Python notice", encoding="utf-8")
    monkeypatch.setattr("build_dist.python_notice", lambda: python)
    output = tmp_path / "licenses"
    collect_notices(output, selected)
    index = (output / "THIRD-PARTY.txt").read_text(encoding="utf-8")
    assert "selected 1.0 — MIT" in index
    assert "metadata_only" not in index and "unused" not in index
    assert (output / "selected/LICENSE").read_text(
        encoding="utf-8"
    ) == "selected MIT notice"


def test_package_notices_exclude_code_and_include_onnxruntime_record(tmp_path):
    info = tmp_path / "onnxruntime-1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Name: onnxruntime\nVersion: 1.0\n", encoding="utf-8"
    )
    files = [
        f"{info.name}/licenses/AUTHORS.rst",
        f"{info.name}/licenses/AUTHORS.py",
        f"{info.name}/licenses/__pycache__/AUTHORS.cpython-314.pyc",
        "onnxruntime/LICENSE",
        "onnxruntime/ThirdPartyNotices.txt",
        "onnxruntime/capi/onnxruntime.dll",
    ]
    for name in files:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    (info / "RECORD").write_text(
        "".join(f"{name},,\n" for name in files), encoding="utf-8"
    )
    package = next(iter(metadata.distributions(path=[str(tmp_path)])))
    assert set(dict(package_notice_files(package))) == {
        "onnxruntime/licenses/AUTHORS.rst",
        "onnxruntime/LICENSE",
        "onnxruntime/ThirdPartyNotices.txt",
    }
