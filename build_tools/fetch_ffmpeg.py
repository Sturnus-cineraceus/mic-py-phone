# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Fetch and verify the Windows FFmpeg build used for local packaging."""

import hashlib
from pathlib import Path, PurePosixPath
import shutil
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile


SHA256 = "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"
URL = "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip"


def prepare_ffmpeg(root, archive=None):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    archive = Path(archive) if archive else root / "release-essentials.zip"
    if not archive.is_file():
        with tempfile.NamedTemporaryFile(
            dir=root, suffix=".part", delete=False
        ) as output:
            temporary = Path(output.name)
            try:
                with urlopen(URL, timeout=45) as response:
                    shutil.copyfileobj(response, output)
            except BaseException:
                output.close()
                temporary.unlink(missing_ok=True)
                raise
        temporary.replace(archive)
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SHA256:
            raise ValueError(f"FFmpeg archive SHA-256 mismatch: {archive}")

    binary = root / "bin" / "ffmpeg.exe"
    notice = root / "FFmpeg-LICENSE.txt"
    binary.parent.mkdir(exist_ok=True)
    with ZipFile(archive) as zipped:
        names = {
            PurePosixPath(name).name: name
            for name in zipped.namelist()
            if not name.endswith("/")
        }
        release = PurePosixPath(names["ffmpeg.exe"]).parts[0]
        for name, path in [("ffmpeg.exe", binary), ("LICENSE", notice)]:
            with zipped.open(names[name]) as source, path.open("wb") as target:
                shutil.copyfileobj(source, target)
    return binary, notice, release
