# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Application information and local documents for the settings screen."""

import sys
import webbrowser
from importlib import metadata
from pathlib import Path

from .paths import RESOURCE_ROOT
from .version import get_build_info


APP_NAME = "Live Subtitle Generator"
APP_LICENSE = "GPL-3.0-or-later"
REPOSITORY = "https://github.com/Sturnus-cineraceus/mic-py-phone"
APP_LICENSE_FILE = "live-subtitle-generator-LICENSE.txt"
THIRD_PARTY_INDEX = "THIRD-PARTY.txt"

# Some wheels register their notices under the import package in RECORD.
PACKAGE_NOTICE_PATHS = {
    "onnxruntime": {"onnxruntime/LICENSE", "onnxruntime/ThirdPartyNotices.txt"},
}

# Runtime distributions to look up when running from a source checkout.
SOURCE_PACKAGES = (
    "anyio",
    "appdirs",
    "av",
    "bottle",
    "certifi",
    "cffi",
    "clr-loader",
    "ctranslate2",
    "faster-whisper",
    "filelock",
    "flatbuffers",
    "fsspec",
    "h11",
    "httpcore",
    "httpx",
    "huggingface-hub",
    "idna",
    "numpy",
    "onnxruntime",
    "packaging",
    "pedalboard",
    "Pillow",
    "protobuf",
    "proxy_tools",
    "pycparser",
    "pystray",
    "pythonnet",
    "pywebview",
    "PyYAML",
    "scipy",
    "six",
    "sounddevice",
    "tokenizers",
    "tqdm",
    "typing-extensions",
    "webrtcvad-wheels",
)


def package_license(package):
    info = package.metadata
    name = info["Name"]
    license_name = (
        info.get("License-Expression")
        or info.get("License")
        or ", ".join(
            classifier.split(" :: ")[-1]
            for classifier in info.get_all("Classifier", ())
            if classifier.startswith("License :: ")
        )
        or "See package notices"
    )
    return f"{name} {package.version} — {license_name.splitlines()[0]}"


def package_notice_files(package):
    name = package.metadata["Name"]
    additional = PACKAGE_NOTICE_PATHS.get(name.lower(), ())
    for file in package.files or ():
        if file.as_posix() in additional:
            yield f"{name}/{file.name}", package.locate_file(file)
            continue
        if file.suffix.lower() in {".py", ".pyc", ".pyo"}:
            continue
        if file.parts[0].endswith(".dist-info") and any(
            part.lower() == "licenses"
            or part.lower().startswith(("license", "copying", "notice"))
            for part in file.parts[1:]
        ):
            yield f"{name}/{'/'.join(file.parts[1:])}", package.locate_file(file)


def native_notices(root):
    vendor = root / "native" / "vendor"
    return {
        "Stretch-LICENSE.txt": vendor / "Stretch-LICENSE.txt",
        "Linear-LICENSE.txt": vendor / "signalsmith-linear" / "LICENSE.txt",
    }


def python_notice():
    return Path(sys.base_prefix) / "LICENSE.txt"


def source_third_party(root):
    rows = [f"Python {sys.version.split()[0]}"]
    files = {"Python-LICENSE.txt": python_notice()}
    if (root / "build" / "voice" / "pymic_voice.dll").is_file():
        rows.append("Signalsmith Stretch and Signalsmith Linear — MIT")
        files.update(native_notices(root))
    ffmpeg = root / "build" / "ffmpeg" / "FFmpeg-LICENSE.txt"
    if ffmpeg.is_file() and (ffmpeg.parent / "bin" / "ffmpeg.exe").is_file():
        rows.append("FFmpeg — see accompanying license")
        files[ffmpeg.name] = ffmpeg
    for name in SOURCE_PACKAGES:
        try:
            package = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        rows.append(package_license(package))
        files.update(package_notice_files(package))
    return "開発環境のライセンス情報\n\n" + "\n".join(rows), {
        name: path for name, path in files.items() if path.is_file()
    }


def about_info():
    return {
        "name": APP_NAME,
        "license": APP_LICENSE,
        "repository": REPOSITORY,
        "build": get_build_info(),
    }


def open_repository():
    return webbrowser.open(REPOSITORY)


def about_documents(document):
    root = RESOURCE_ROOT
    frozen = getattr(sys, "frozen", False)
    licenses = root / "licenses"
    if document == "license":
        files = {"LICENSE": licenses / APP_LICENSE_FILE if frozen else root / "LICENSE"}
    elif document == "changelog":
        files = {"CHANGELOG.md": root / "CHANGELOG.md"}
    elif document == "third-party":
        if frozen:
            files = {THIRD_PARTY_INDEX: licenses / THIRD_PARTY_INDEX}
            files.update(
                (path.relative_to(licenses).as_posix(), path)
                for path in sorted(licenses.rglob("*"))
                if path.is_file() and path != licenses / APP_LICENSE_FILE
            )
        else:
            index, files = source_third_party(root)
            return [{"name": THIRD_PARTY_INDEX, "text": index}, *_read_documents(files)]
    else:
        raise ValueError("Unknown About document")
    return _read_documents(files)


def _read_documents(files):
    return [
        {"name": name, "text": path.read_text(encoding="utf-8-sig", errors="replace")}
        for name, path in files.items()
    ]
