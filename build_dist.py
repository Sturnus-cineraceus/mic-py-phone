# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Build and audit portable Windows distributions with PyInstaller."""

import argparse
from importlib import metadata
import os
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys

from pymic.version import read_version, make_build_info, SEMVER

from build_tools.fetch_ffmpeg import prepare_ffmpeg, SHA256, URL


ROOT = Path(__file__).resolve().parent
ASR_PACKAGES = (
    "faster-whisper",
    "ctranslate2",
    "av",
    "onnxruntime",
    "tokenizers",
    "huggingface-hub",
    "filelock",
    "fsspec",
    "httpx",
    "httpcore",
    "anyio",
    "certifi",
    "h11",
    "idna",
    "tqdm",
    "PyYAML",
    "protobuf",
    "flatbuffers",
    "packaging",
    "typing-extensions",
)
APP_PACKAGES = (
    "pywebview",
    "pystray",
    "Pillow",
    "six",
    "pythonnet",
    "clr-loader",
    "bottle",
    "proxy_tools",
    "sounddevice",
    "cffi",
    "pycparser",
    "numpy",
    "scipy",
    "pedalboard",
    "webrtcvad-wheels",
    "appdirs",
    "pyinstaller",
)


def collect_notices(destination, ffmpeg, release, asr):
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "LICENSE", destination / "live-subtitle-generator-LICENSE.txt")
    shutil.copy2(ffmpeg, destination / ffmpeg.name)
    vendor = ROOT / "native" / "vendor"
    shutil.copy2(vendor / "Stretch-LICENSE.txt", destination)
    shutil.copy2(
        vendor / "signalsmith-linear" / "LICENSE.txt",
        destination / "Linear-LICENSE.txt",
    )
    rows = [
        "Signalsmith Stretch 1.3.2 and Signalsmith Linear 0.6.6: MIT; see accompanying licenses.",
        f"FFmpeg: {release}",
        f"Archive: {URL}",
        f"Archive SHA-256: {SHA256}",
        "Build and source references: https://www.gyan.dev/ffmpeg/builds/",
        "FFmpeg source revision: https://github.com/FFmpeg/FFmpeg/commit/74e4393595",
        "FFmpeg license and redistribution terms: https://ffmpeg.org/legal.html",
        "",
        "Python distributions and license identifiers (see accompanying notices):",
    ]
    for name in (*APP_PACKAGES, *(ASR_PACKAGES if asr else ())):
        try:
            package = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        license_name = (
            package.metadata.get("License-Expression")
            or package.metadata.get("License")
            or ""
        )
        license_name = (license_name.splitlines() or [""])[0]
        rows.append(f"{name} {package.version} {license_name}")
        for file in package.files or ():
            if ".dist-info" not in file.parts[0] or not any(
                part.lower() == "licenses"
                or part.lower().startswith(("license", "copying", "notice"))
                for part in file.parts[1:]
            ):
                continue
            target = destination / name / Path(*file.parts[1:])
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(package.locate_file(file), target)
    (destination / "THIRD-PARTY.txt").write_text(
        "\n".join(rows) + "\n", encoding="utf-8"
    )


def audit_names(names, asr):
    paths = [PurePosixPath(str(name).replace("\\", "/").lower()) for name in names]
    silero_asset = PurePosixPath("faster_whisper/assets/silero_vad_v6.onnx")
    silero_paths = {silero_asset, PurePosixPath("_internal") / silero_asset}
    forbidden = [
        str(path)
        for path in paths
        if not (asr and path in silero_paths)
        if set(path.parts)
        & {
            "models",
            ".git",
            ".pymic_data",
            ".venv",
            "tests",
            "logs",
            "recordings",
            "sessions",
        }
        or path.name == "model.bin"
        or path.suffix
        in {
            ".wav",
            ".mp3",
            ".flac",
            ".ogg",
            ".m4a",
            ".opus",
            ".onnx",
            ".safetensors",
            ".gguf",
            ".ckpt",
            ".pt",
            ".pth",
            ".part",
        }
    ]
    required = {
        "pymic_voice.dll",
        "stretch-license.txt",
        "linear-license.txt",
        "voice.js",
        "ffmpeg.exe",
        "index.html",
        "ffmpeg-license.txt",
        "live-subtitle-generator-license.txt",
        "third-party.txt",
    }
    missing = required - {path.name for path in paths}
    for asset in ("subtitle.html", "subtitle.css", "subtitle.js"):
        if not any(path.parts[-3:] == ("web", "subtitle", asset) for path in paths):
            missing.add(asset)
    if asr and not any(
        "ctranslate2" in path.parts and path.suffix == ".pyd" for path in paths
    ):
        missing.add("CTranslate2 binary extension")
    if asr and silero_paths.isdisjoint(paths):
        missing.add("Silero VAD asset")
    if forbidden or missing:
        raise RuntimeError(
            f"Distribution audit failed. Unexpected: {forbidden}, missing: {sorted(missing)}"
        )


def installed_versions(packages):
    versions = {}
    for package in packages:
        try:
            versions[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            versions[package] = None
    return versions


def distribution_name(version, mode):
    if not SEMVER.fullmatch(version):
        raise ValueError("Invalid SemVer")
    return (
        f"live-subtitle-generator-{version}-windows-x64.zip"
        if mode == "onedir"
        else f"live-subtitle-generator-{version}-portable.exe"
    )


def windows_version_resource(version, filename):
    match = SEMVER.fullmatch(version)
    if not match:
        raise ValueError("Invalid SemVer")
    numbers = tuple(map(int, match.group(1, 2, 3))) + (0,)
    if any(n > 65535 for n in numbers):
        raise ValueError("Windows version components must not exceed 65535")
    numeric = ".".join(map(str, numbers))
    strings = {
        "ProductName": "Live Subtitle Generator",
        "FileDescription": "Live Subtitle Generator",
        "FileVersion": numeric,
        "ProductVersion": version,
        "OriginalFilename": filename,
    }
    entries = ",\n".join(
        f"StringStruct({key!r}, {value!r})" for key, value in strings.items()
    )
    return f"""VSVersionInfo(ffi=FixedFileInfo(filevers={numbers!r}, prodvers={numbers!r}, mask=0x3f, flags=0, OS=0x40004, fileType=0x1, subtype=0, date=(0, 0)), kids=[StringFileInfo([StringTable('040904B0', [{entries}])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])"""


def build(mode, binary, notices, asr):
    from PyInstaller.archive.readers import CArchiveReader

    name = "LiveSubtitleGenerator"
    work = ROOT / "build" / "packaging"
    dist = ROOT / "dist"
    work.mkdir(parents=True, exist_ok=True)
    info = work / "build-info.json"
    version = read_version()
    info.write_text(
        json.dumps(
            make_build_info(
                version,
                installed_versions((*APP_PACKAGES, *(ASR_PACKAGES if asr else ()))),
            ),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    resource = work / f"version-{mode}.txt"
    resource.write_text(
        windows_version_resource(version, f"{name}.exe"), encoding="utf-8"
    )
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--noupx",
        "--windowed",
        f"--{mode}",
        "--version-file",
        str(resource),
        "--name",
        name,
        "--specpath",
        str(work / "specs"),
        "--workpath",
        str(work / "work"),
        "--distpath",
        str(dist),
        "--add-data",
        f"{ROOT / 'web'}:web",
        "--add-data",
        f"{notices}:licenses",
        "--add-data",
        f"{info}:.",
        "--add-data",
        f"{ROOT / 'VERSION'}:.",
        "--add-binary",
        f"{binary}:.",
        "--add-binary",
        f"{ROOT / 'build/voice/pymic_voice.dll'}:.",
        "--additional-hooks-dir",
        str(ROOT / "build_tools" / "pyinstaller_hooks"),
        "--exclude-module",
        "pytest",
        "--exclude-module",
        "matplotlib",
        "--exclude-module",
        "hf_xet",
    ]
    if asr:
        command += [
            "--collect-binaries",
            "ctranslate2",
            "--collect-data",
            "faster_whisper",
        ]
    else:
        command += ["--exclude-module", "faster_whisper"]
    command.append(str(ROOT / "main.py"))
    env = dict(os.environ, PYINSTALLER_CONFIG_DIR=str(work / "cache"))
    subprocess.run(command, cwd=ROOT, env=env, check=True)
    folder = dist / name
    exe = (folder if mode == "onedir" else dist) / f"{name}.exe"
    archive = CArchiveReader(str(exe))
    names = list(archive.toc)
    if mode == "onedir":
        names += [
            path.relative_to(folder) for path in folder.rglob("*") if path.is_file()
        ]
    audit_names(names, asr)
    print(f"Audited {len(names)} entries: {exe}", flush=True)
    return folder if mode == "onedir" else exe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("onedir", "onefile", "both"), default="both")
    parser.add_argument("--ffmpeg-archive", type=Path)
    parser.add_argument("--without-asr", action="store_true")
    parser.add_argument(
        "--distribution",
        action="store_true",
        help="Create versioned distribution artifacts",
    )
    args = parser.parse_args()
    version = read_version()
    if sys.platform != "win32":
        parser.error("Windows build requires Windows")
    if args.distribution and (
        sys.maxsize <= 2**32
        or __import__("platform").machine().lower() not in ("amd64", "x86_64")
    ):
        parser.error(
            "Versioned Windows x64 distributions require an x64 Python environment"
        )
    asr = not args.without_asr
    if asr:
        try:
            metadata.version("faster-whisper")
        except metadata.PackageNotFoundError:
            parser.error("Install requirements-asr.txt or use --without-asr")
    subprocess.run([str(ROOT / "build_tools/build_voice.cmd")], check=True)
    binary, ffmpeg, release = prepare_ffmpeg(
        ROOT / "build" / "ffmpeg", args.ffmpeg_archive
    )
    notices = ROOT / "build" / "packaging" / ("notices-asr" if asr else "notices-core")
    collect_notices(notices, ffmpeg, release, asr)
    for mode in ("onedir", "onefile") if args.mode == "both" else (args.mode,):
        artifact = build(mode, binary, notices, asr)
        if args.distribution:
            destination = ROOT / "dist" / distribution_name(version, mode)
            if mode == "onedir":
                shutil.make_archive(
                    str(destination.with_suffix("")),
                    "zip",
                    root_dir=artifact.parent,
                    base_dir=artifact.name,
                )
            else:
                shutil.copy2(artifact, destination)
            print(f"Distribution: {destination}")


if __name__ == "__main__":
    main()
