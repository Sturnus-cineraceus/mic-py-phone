# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import pytest

from importlib import metadata

from build_dist import (
    audit_names,
    bundled_distributions,
    collect_notices,
    collect_pyav_notices,
    collect_webview2_notices,
    keep_release_file,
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
    ):
        assert not keep_release_file((excluded, "", "DATA"))
        with pytest.raises(RuntimeError, match=excluded):
            audit_names([*release_files, excluded], asr=False, distribution=True)
    assert keep_release_file(("folder\\libportaudio64bit.dll", "", "BINARY"))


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


def test_pyav_notices_match_the_analyzed_native_payload(tmp_path, monkeypatch):
    from hashlib import sha256

    notices = tmp_path / "av" / "19.0.2"
    notices.mkdir(parents=True)
    (notices / "SOURCES.txt").write_text("Corresponding sources", encoding="utf-8")
    dll = tmp_path / "codec.dll"
    dll.write_bytes(b"verified binary")
    digest = sha256(dll.read_bytes()).hexdigest()
    (notices / "DLL-SHA256.txt").write_text(f"{digest}  codec.dll\n", encoding="ascii")
    monkeypatch.setattr("build_dist.UPSTREAM_LICENSES", tmp_path)
    binaries = [("av.libs\\Codec.dll", str(dll), "BINARY")]
    output = tmp_path / "licenses"
    assert not collect_pyav_notices(output, [("codec.dll", str(dll), "BINARY")])
    assert collect_pyav_notices(output, binaries)
    assert (output / "av-native/SOURCES.txt").is_file()
    dll.write_bytes(b"different binary")
    with pytest.raises(RuntimeError, match="PyAV DLL hash"):
        collect_pyav_notices(output, binaries)
    with pytest.raises(RuntimeError, match="PyAV DLL inventory"):
        collect_pyav_notices(output, [("av.libs/other.dll", str(dll), "BINARY")])


def test_webview2_notices_exclude_unrelated_webview_dlls(tmp_path, monkeypatch):
    from hashlib import sha256

    sdk = tmp_path / "webview2" / "1.0.3856.49"
    sdk.mkdir(parents=True)
    (sdk / "NOTICE.txt").touch()
    dll = tmp_path / "WebView2Loader.dll"
    dll.write_bytes(b"sdk binary")
    path = "runtimes/win-x64/native/webview2loader.dll"
    (sdk / "DLL-SHA256.txt").write_text(
        f"{sha256(dll.read_bytes()).hexdigest()}  {path}\n", encoding="ascii"
    )
    monkeypatch.setattr("build_dist.UPSTREAM_LICENSES", tmp_path)
    binaries = [
        ("webview/lib/WebBrowserInterop.x64.dll", str(dll), "BINARY"),
        (f"webview/lib/{path}", str(dll), "BINARY"),
    ]
    output = tmp_path / "licenses"
    assert collect_webview2_notices(output, binaries)
    assert (output / "webview2-sdk/NOTICE.txt").is_file()
