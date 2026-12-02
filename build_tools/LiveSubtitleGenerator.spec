# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

import argparse
import json
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

root = Path(SPECPATH).resolve().parent
sys.path.insert(0, str(root))
from build_dist import (
    BUILD_ONLY_MODULES,
    bundled_distributions,
    collect_notices,
    keep_release_file,
)
from pymic.version import make_build_info, read_version

parser = argparse.ArgumentParser()
parser.add_argument("mode", choices=("onedir", "onefile"))
parser.add_argument("version_resource")
parser.add_argument("staging", type=Path)
parser.add_argument("--asr", action="store_true")
parser.add_argument("--distribution", action="store_true")
args = parser.parse_args()

datas = [
    (str(root / name), dest)
    for name, dest in (
        ("web", "web"),
        ("VERSION", "."),
        ("CHANGELOG.md", "."),
    )
]
binaries = [(str(root / "build/voice/pymic_voice.dll"), ".")]
excludes = [*BUILD_ONLY_MODULES, "matplotlib", "hf_xet"]
if args.asr:
    datas += collect_data_files("faster_whisper")
    binaries += collect_dynamic_libs("ctranslate2")
else:
    excludes.append("faster_whisper")

a = Analysis(
    [str(root / "main.py")],
    binaries=binaries,
    datas=datas,
    hookspath=[str(root / "build_tools/pyinstaller_hooks")],
    runtime_hooks=(
        [str(root / "build_tools/pyinstaller_hooks/rthook_portaudio_x64.py")]
        if args.distribution else []
    ),
    excludes=excludes,
)

if args.distribution:
    a.binaries = list(filter(keep_release_file, a.binaries))
    a.datas = list(filter(keep_release_file, a.datas))

packages = bundled_distributions([*a.pure, *a.binaries, *a.datas, *a.scripts])
notices = args.staging / "licenses"
collect_notices(notices, packages, a.binaries)
info = args.staging / "build-info.json"
versions = {package.metadata["Name"]: package.version for package in packages}
info.write_text(
    json.dumps(make_build_info(read_version(), versions), ensure_ascii=False, indent=2),
    encoding="utf-8",
)
a.datas.append((info.name, str(info), "DATA"))
for path in sorted(notices.rglob("*")):
    if path.is_file():
        a.datas.append((path.relative_to(args.staging).as_posix(), str(path), "DATA"))

pyz = PYZ(a.pure)
exe_options = dict(
    name="LiveSubtitleGenerator",
    console=False,
    upx=False,
    version=args.version_resource,
)
if args.mode == "onefile":
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, **exe_options)
else:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **exe_options)
    coll = COLLECT(exe, a.binaries, a.datas, name="LiveSubtitleGenerator", upx=False)
