# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Build Windows executables with PyInstaller and the release installer with Inno Setup."""

import argparse
from importlib import metadata
import os
from pathlib import Path, PurePosixPath
import re
from tempfile import TemporaryDirectory
import shutil
import ssl
import subprocess
import sys

from pymic.about import (
    APP_LICENSE_FILE,
    APP_NAME,
    THIRD_PARTY_INDEX,
    native_notices,
    package_license,
    package_notice_files,
    python_notice,
)
from pymic.version import read_version, SEMVER

ROOT = Path(__file__).resolve().parent
UPSTREAM_LICENSES = ROOT / "build_tools" / "licenses"
BUILD_ONLY_MODULES = ("pytest", "_pytest", "wheel", "numpy._core._multiarray_tests")
PYAV_NOTICE_INDEX = "av-native/SOURCES.txt"
WEBVIEW2_DLLS = {
    "microsoft.web.webview2.core.dll",
    "microsoft.web.webview2.winforms.dll",
    "webview2loader.dll",
}
EXTERNAL_RUNTIME_PREFIXES = (
    "api-ms-win-crt-",
    "ucrtbase",
    "concrt140",
    "msvcp140",
    "vcruntime140",
    "vcomp140",
    "libiomp5md",
)


def is_external_runtime(name):
    return name.endswith(".dll") and (
        name.startswith(EXTERNAL_RUNTIME_PREFIXES)
        or name.startswith(("cublas", "cudart", "cudnn"))
    )


def keep_release_file(entry):
    name = PurePosixPath(entry[0].replace("\\", "/").lower()).name
    if name.startswith("libportaudio"):
        return name == "libportaudio64bit.dll"
    return not is_external_runtime(name)


def numpy_runtime_alias():
    """Read the MSVC DLL filename from the official NumPy wheel's RECORD."""
    aliases = [
        path.name
        for path in metadata.files("numpy") or ()
        if path.parent.name == "numpy.libs" and path.name.lower().startswith("msvcp")
    ]
    if not aliases:
        return ""
    if len(aliases) != 1 or not re.fullmatch(r"msvcp140-[0-9a-f]{32}\.dll", aliases[0]):
        raise RuntimeError(f"Review the NumPy wheel's MSVC requirements: {aliases}")
    return aliases[0]


def bundled_distributions(entries):
    """Match analyzed sources against distribution file records."""
    sources = {Path(source).resolve() for _, source, _ in entries if source}
    packages = []
    for package in metadata.distributions():
        is_bootloader = package.metadata["Name"].lower() == "pyinstaller"
        if is_bootloader or any(
            not file.parts[0].endswith(".dist-info")
            and package.locate_file(file).resolve() in sources
            for file in package.files or ()
        ):
            packages.append(package)
    return sorted(packages, key=lambda package: package.metadata["Name"].lower())


def collect_notices(destination, packages, binaries=()):
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "LICENSE", destination / APP_LICENSE_FILE)
    shutil.copy2(python_notice(), destination / "Python-LICENSE.txt")
    for name, source in native_notices(ROOT).items():
        shutil.copy2(source, destination / name)
    rows = [
        f"Python {sys.version.split()[0]} — Python Software Foundation License",
        "Signalsmith Stretch 1.3.2 and Signalsmith Linear 0.6.6: MIT; see accompanying licenses.",
    ]
    versions = {
        package.metadata["Name"].lower(): package.version for package in packages
    }
    names = {
        PurePosixPath(name.replace("\\", "/").lower()).name for name, _, _ in binaries
    }
    native = [
        ("av", "19.0.2", "av/19.0.2", "av-native"),
        ("ctranslate2", "4.9.1", "onednn/3.1.1", "onednn"),
        ("faster-whisper", "1.2.1", "silero-vad/6", "silero-vad"),
        ("pywebview", "6.2.1", "webview2/1.0.3856.49", "webview2-sdk"),
        ("sounddevice", "0.5.6", "portaudio/19.7.0", "portaudio"),
    ]
    for package, wheel_version, upstream, folder in native:
        if package not in versions:
            continue
        if package == "sounddevice" and "libportaudio64bit.dll" not in names:
            continue
        if versions[package] != wheel_version:
            raise RuntimeError(
                f"Update the native notices for {package} {versions[package]}"
            )
        shutil.copytree(UPSTREAM_LICENSES / upstream, destination / folder)
        rows.append(f"{folder}: see {folder}/")
    if "libssl-3.dll" in names:
        shutil.copytree(UPSTREAM_LICENSES / "openssl/3.5", destination / "openssl")
        rows.append(f"{ssl.OPENSSL_VERSION}: see openssl/")
    rows += [
        "",
        "Python distributions and license identifiers (see accompanying notices):",
    ]
    for package in packages:
        rows.append(package_license(package))
        notices = dict(package_notice_files(package))
        name = package.metadata["Name"].lower()
        if name in {"ctranslate2", "tokenizers"} and not notices:
            upstream = UPSTREAM_LICENSES / name / package.version / "LICENSE"
            if upstream.is_file():
                notices[f"{name}/LICENSE"] = upstream
        for name, source in notices.items():
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    (destination / THIRD_PARTY_INDEX).write_text(
        "\n".join(rows) + "\n", encoding="utf-8"
    )


def audit_names(names, asr, distribution=False):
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
            "__pycache__",
            "logs",
            "recordings",
            "sessions",
        }
        or path.name in {"model.bin", "ffmpeg.exe"}
        or (
            path.parts[-3:-1] == ("numpy", "_core")
            and path.name.startswith("_multiarray_tests.")
        )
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
            ".pyc",
            ".pyo",
        }
    ]
    required = {
        "pymic_voice.dll",
        "stretch-license.txt",
        "linear-license.txt",
        "voice.js",
        "index.html",
        APP_LICENSE_FILE.lower(),
        THIRD_PARTY_INDEX.lower(),
        "python-license.txt",
        "changelog.md",
        "about.js",
        "version",
        "build-info.json",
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
    if asr:
        for notice in ("license", "thirdpartynotices.txt"):
            if not any(
                path.parts[-3:] == ("licenses", "onnxruntime", notice) for path in paths
            ):
                missing.add(f"ONNX Runtime notice: {notice}")
    if not any(
        path.parent.name == "av.libs" and path.suffix == ".dll" for path in paths
    ):
        missing.add("PyAV shared DLLs for MP3 recording")
    if distribution:
        portaudio = {
            path.name for path in paths if path.name.startswith("libportaudio")
        }
        if "libportaudio64bit.dll" not in portaudio:
            missing.add("Windows x64 PortAudio")
        for notice in ("license.txt", "sources.txt"):
            if not any(
                path.parts[-3:] == ("licenses", "portaudio", notice) for path in paths
            ):
                missing.add(f"PortAudio notice: {notice}")
        forbidden.extend(sorted(portaudio - {"libportaudio64bit.dll"}))
        forbidden.extend(str(path) for path in paths if is_external_runtime(path.name))
    pyav_notice = PurePosixPath("licenses", PYAV_NOTICE_INDEX.lower())
    if not any(path.parts[-3:] == pyav_notice.parts for path in paths):
        missing.add(f"PyAV notice: {PYAV_NOTICE_INDEX}")
    if any(path.name in WEBVIEW2_DLLS for path in paths):
        for notice in ("license.txt", "notice.txt", "sources.txt"):
            if not any(
                path.parts[-3:] == ("licenses", "webview2-sdk", notice)
                for path in paths
            ):
                missing.add(f"WebView2 SDK notice: {notice}")
    if forbidden or missing:
        raise RuntimeError(
            f"Distribution audit failed. Unexpected: {forbidden}, missing: {sorted(missing)}"
        )


def distribution_name(version):
    if not SEMVER.fullmatch(version):
        raise ValueError("Invalid SemVer")
    return f"live-subtitle-generator-{version}-windows-x64-setup"


def windows_version_resource(version, filename):
    match = SEMVER.fullmatch(version)
    if not match:
        raise ValueError("Invalid SemVer")
    numbers = tuple(map(int, match.group(1, 2, 3))) + (0,)
    if any(n > 65535 for n in numbers):
        raise ValueError("Windows version components must not exceed 65535")
    numeric = ".".join(map(str, numbers))
    strings = {
        "ProductName": APP_NAME,
        "FileDescription": APP_NAME,
        "FileVersion": numeric,
        "ProductVersion": version,
        "OriginalFilename": filename,
    }
    entries = ",\n".join(
        f"StringStruct({key!r}, {value!r})" for key, value in strings.items()
    )
    return f"""VSVersionInfo(ffi=FixedFileInfo(filevers={numbers!r}, prodvers={numbers!r}, mask=0x3f, flags=0, OS=0x40004, fileType=0x1, subtype=0, date=(0, 0)), kids=[StringFileInfo([StringTable('040904B0', [{entries}])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])"""


def build(mode, asr, distribution=False):
    from PyInstaller.archive.readers import CArchiveReader

    name = "LiveSubtitleGenerator"
    work = ROOT / "build" / "packaging"
    dist = work / "release" if distribution else ROOT / "dist"
    work.mkdir(parents=True, exist_ok=True)
    version = read_version()
    resource = work / f"version-{mode}.txt"
    resource.write_text(
        windows_version_resource(version, f"{name}.exe"), encoding="utf-8"
    )
    env = dict(os.environ, PYINSTALLER_CONFIG_DIR=str(work / "cache"))
    with TemporaryDirectory(prefix="resources-", dir=work) as staging:
        command = [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--workpath",
            str(work / "work"),
            "--distpath",
            str(dist),
            str(ROOT / "build_tools/LiveSubtitleGenerator.spec"),
            "--",
            mode,
            str(resource),
            staging,
        ]
        if asr:
            command.append("--asr")
        if distribution:
            command.append("--distribution")
        subprocess.run(command, cwd=ROOT, env=env, check=True)
    folder = dist / name
    exe = (folder if mode == "onedir" else dist) / f"{name}.exe"
    archive = CArchiveReader(str(exe))
    python_modules = archive.open_embedded_archive("PYZ.pyz").toc
    unexpected = sorted(
        name
        for name in python_modules
        if any(
            name == module or name.startswith(f"{module}.")
            for module in BUILD_ONLY_MODULES
        )
    )
    if unexpected:
        raise RuntimeError(f"Unexpected build-only modules in PYZ: {unexpected}")
    names = list(archive.toc)
    if mode == "onedir":
        names += [
            path.relative_to(folder) for path in folder.rglob("*") if path.is_file()
        ]
    audit_names(names, asr, distribution)
    print(f"Audited {len(names)} entries: {exe}", flush=True)
    return folder if mode == "onedir" else exe


def build_installer(compiler, artifact, version, asr, numpy_alias):
    dist = ROOT / "dist"
    output_name = distribution_name(version)
    license_dir = artifact / "_internal" / "licenses"
    shutil.copy2(
        Path(compiler).with_name("license.txt"), license_dir / "Inno-Setup.txt"
    )
    with TemporaryDirectory(
        prefix="setup-", dir=ROOT / "build" / "packaging"
    ) as staging:
        staging = Path(staging)
        subprocess.run(
            [
                compiler,
                f"/DAppVersion={version}",
                f"/DPayloadDir={artifact}",
                f"/DNumpyAlias={numpy_alias}",
                f"/DNeedsIntel={int(asr)}",
                f"/O{staging}",
                f"/F{output_name}",
                str(ROOT / "build_tools" / "windows-installer.iss"),
            ],
            check=True,
        )
        dist.mkdir(exist_ok=True)
        destination = dist / f"{output_name}.exe"
        (staging / destination.name).replace(destination)
        notices = dist / f"licenses-{version}"
        shutil.make_archive(str(notices), "zip", root_dir=license_dir)
        print(f"Distribution: {destination}")
        print(f"Notices: {notices}.zip")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("onedir", "onefile", "both"))
    parser.add_argument("--without-asr", action="store_true")
    parser.add_argument(
        "--distribution",
        action="store_true",
        help="Create the versioned Windows x64 installer from an onedir build",
    )
    parser.add_argument("--iscc", help="Path to the Inno Setup compiler (ISCC.exe)")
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
    if args.distribution and args.mode not in (None, "onedir"):
        parser.error("--distribution builds the installer from onedir only")
    compiler = None
    if args.distribution:
        compiler = shutil.which(args.iscc or "ISCC.exe")
        if not compiler:
            parser.error("Install Inno Setup and pass --iscc with the path to ISCC.exe")
    elif args.iscc:
        parser.error("--iscc requires --distribution")
    asr = not args.without_asr
    try:
        metadata.version("av")
    except metadata.PackageNotFoundError:
        parser.error("Install requirements.txt to include PyAV for MP3 recording")
    if asr:
        try:
            metadata.version("faster-whisper")
        except metadata.PackageNotFoundError:
            parser.error("Install requirements-asr.txt or use --without-asr")
    numpy_alias = numpy_runtime_alias() if args.distribution else ""
    subprocess.run([str(ROOT / "build_tools/build_voice.cmd")], check=True)
    if args.distribution:
        artifact = build("onedir", asr, distribution=True)
        build_installer(compiler, artifact, version, asr, numpy_alias)
    else:
        modes = ("onedir", "onefile") if args.mode in (None, "both") else (args.mode,)
        for mode in modes:
            build(mode, asr)


if __name__ == "__main__":
    main()
