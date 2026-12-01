# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import pytest

from build_dist import audit_names


def test_packaging_audits_both_model_types_and_required_runtime():
    files = [
        "_internal/pymic_voice.dll",
        "licenses/Stretch-LICENSE.txt",
        "licenses/Linear-LICENSE.txt",
        "web/js/voice.js",
        "_internal/ffmpeg.exe",
        "web/index.html",
        "web/subtitle/subtitle.html",
        "web/subtitle/subtitle.css",
        "web/subtitle/subtitle.js",
        "licenses/FFmpeg-LICENSE.txt",
        "licenses/live-subtitle-generator-LICENSE.txt",
        "licenses/THIRD-PARTY.txt",
    ]
    audit_names(files, asr=False)
    with pytest.raises(RuntimeError, match="live-subtitle-generator-license.txt"):
        audit_names(
            [f for f in files if "live-subtitle-generator-LICENSE" not in f], asr=False
        )
    with pytest.raises(RuntimeError, match="CTranslate2"):
        audit_names(files, asr=True)
    asr_files = [*files, "ctranslate2/_ext.pyd"]
    silero = "faster_whisper/assets/silero_vad_v6.onnx"
    with pytest.raises(RuntimeError, match="Silero VAD asset"):
        audit_names(asr_files, asr=True)
    audit_names([*asr_files, f"_internal/{silero}"], asr=True)
    audit_names([*asr_files, silero], asr=True)
    for forbidden in (
        "models/small/model.bin",
        "faster_whisper/assets/silero.onnx",
        silero,
        "inputs/user.wav",
        "inputs/user.mp3",
    ):
        with pytest.raises(RuntimeError, match=forbidden):
            audit_names([*files, forbidden], asr=False)


def test_build_versions_allow_optional_packages_without_metadata(monkeypatch):
    from build_dist import installed_versions
    from importlib.metadata import PackageNotFoundError

    def missing(name):
        if name == "optional":
            raise PackageNotFoundError(name)
        return "1.0"

    monkeypatch.setattr("build_dist.metadata.version", missing)
    assert installed_versions(["present", "optional"]) == {
        "present": "1.0",
        "optional": None,
    }
