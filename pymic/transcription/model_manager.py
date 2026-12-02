# Copyright (c) 2026 frontier lord
# SPDX-License-Identifier: GPL-3.0-or-later

"""Explicit, revision-pinned model installation in a portable directory."""

import hashlib
import json
import shutil
import stat
import tempfile
import threading
from pathlib import Path
from urllib.request import urlopen

from ..paths import application_directory

_TOKENIZER = (2203239, "7818adb6de9fa3064d3ff81226fdd675be1f6344")
_VOCABULARY = (459861, "c9074644d9d1205686f16d411564729461324b75")
CATALOG = {
    "small": (
        "536b0662742c02347bc0e980a01041f333bce120",
        {
            "config.json": (2370, "e5047537059bd8f182d9ca64c470201585015187"),
            "tokenizer.json": _TOKENIZER,
            "vocabulary.txt": _VOCABULARY,
            "model.bin": (
                483546902,
                "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
            ),
        },
    ),
    "base": (
        "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66",
        {
            "config.json": (2309, "867cf1a0fece1394e01d55e287ba2f09a577c046"),
            "tokenizer.json": _TOKENIZER,
            "vocabulary.txt": _VOCABULARY,
            "model.bin": (
                145217532,
                "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9",
            ),
        },
    ),
    "large-v3-turbo": (
        "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf",
        {
            "config.json": (2263, "0351d1d6870005e865747b781b5d7c23ea0459cd"),
            "tokenizer.json": (2710337, "17456db595adc78a973f97d69d8cb50bc87c0b1c"),
            "preprocessor_config.json": (
                340,
                "931c77a740890c46365c7ae0c9d350ba3cca908f",
            ),
            "vocabulary.json": (1068114, "0adcd01e7c237205d593b707e66dd5d7bc785d2d"),
            "model.bin": (
                1617884929,
                "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da",
            ),
        },
    ),
}
MODEL_REPOSITORIES = {"large-v3-turbo": "dropbox-dash/faster-whisper-large-v3-turbo"}


class DownloadCancelled(Exception):
    pass


def _reparse_point(path):
    attributes = getattr(path.lstat(), "st_file_attributes", 0)
    return path.is_symlink() or bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _digest(size, expected):
    if len(expected) == 64:
        return hashlib.sha256()
    return hashlib.sha1(f"blob {size}\0".encode(), usedforsecurity=False)


class ModelManager:
    """Download catalog models without using a Hugging Face cache."""

    REQUIRED = frozenset(("model.bin", "config.json", "tokenizer.json"))

    def __init__(self, root=None):
        self.root = (
            Path(root) if root is not None else application_directory() / "models"
        )
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._thread = None
        self._progress = {"state": "idle"}
        self._local_validation = None

    def status(self):
        with self._lock:
            return dict(self._progress)

    def snapshot(self):
        with self._lock:
            return self.models(), dict(self._progress)

    def _update(self, **values):
        with self._lock:
            self._progress.update(values)

    def models(self):
        rows = []
        for name, (_, files) in CATALOG.items():
            path = self.root / name
            installed = path.exists() or path.is_symlink()
            ready = self._installed(path, files)
            rows.append(
                dict(
                    id=name,
                    installed=installed,
                    ready=ready,
                    size=sum(size for size, _ in files.values()),
                )
            )
        return rows

    @staticmethod
    def _installed(path, files):
        try:
            return not _reparse_point(path) and all(
                not _reparse_point(path / name)
                and (path / name).is_file()
                and (path / name).stat().st_size == size
                for name, (size, _) in files.items()
            )
        except OSError:
            return False

    def local_model(self, name):
        path = self.root / name
        if not self._installed(path, CATALOG[name][1]):
            raise ValueError("モデルをダウンロードするか既存モデルを指定してください")
        return path

    def _local_signature(self, path):
        if not path.is_dir():
            raise ValueError("指定した既存モデルのフォルダーが見つかりません。")
        vocabulary = "vocabulary.json"
        if not (path / vocabulary).is_file():
            vocabulary = "vocabulary.txt"
        signatures = []
        for name in sorted(self.REQUIRED | {vocabulary}):
            try:
                file = (path / name).stat()
            except FileNotFoundError as exc:
                raise ValueError(
                    f"既存モデルのファイルが見つかりません ({name})"
                ) from exc
            if not stat.S_ISREG(file.st_mode) or not file.st_size:
                raise ValueError(f"既存モデルのファイルを確認してください ({name})")
            signatures.append(
                (file.st_ino, file.st_size, file.st_mtime_ns, file.st_ctime_ns)
            )
        return path, vocabulary, signatures

    @staticmethod
    def _validate_local_contents(path, vocabulary):
        for name, expected_type in (
            ("config.json", dict),
            ("tokenizer.json", dict),
            (vocabulary, list),
        ):
            if name.endswith(".json"):
                with (path / name).open(encoding="utf-8") as stream:
                    if not isinstance(json.load(stream), expected_type):
                        raise ValueError(f"モデルの JSON 形式が不正です ({name})")
        for name in ("model.bin", vocabulary):
            with (path / name).open("rb") as stream:
                if not stream.read(1):
                    raise ValueError(f"既存モデルのファイルを確認してください ({name})")

    def validate_local(self, directory):
        path = Path(directory)
        _, vocabulary, _ = self._local_signature(path)
        self._validate_local_contents(path, vocabulary)
        return path

    def local_problem(self, path):
        if path is None:
            return "既存モデルのフォルダーを指定してください。"
        try:
            signature = self._local_signature(path)
        except ValueError as exc:
            return str(exc)
        except OSError:
            return "既存モデルのフォルダーまたはファイルを読み取れません。"
        if self._local_validation is None or self._local_validation[0] != signature:
            try:
                self._validate_local_contents(path, signature[1])
                problem = None
            except (OSError, ValueError):
                problem = "既存モデルのファイルを読み込めません。"
            self._local_validation = signature, problem
        return self._local_validation[1]

    def cancel(self):
        with self._lock:
            if self._progress["state"] == "downloading":
                self._cancel.set()
                self._progress["state"] = "cancelling"

    def close(self):
        self.cancel()
        if self._thread is not None:
            self._thread.join()

    def download(self, name):
        _, files = CATALOG[name]
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise ValueError("別のモデル操作が実行中です")
            if (self.root / name).exists() or (self.root / name).is_symlink():
                raise ValueError("保存先に同名のフォルダーがあります")
            self._cancel.clear()
            self._progress = dict(
                state="downloading",
                model=name,
                received=0,
                total=sum(size for size, _ in files.values()),
            )
            self._thread = threading.Thread(
                target=self._download, args=(name,), daemon=True
            )
            self._thread.start()

    def _download(self, name):
        revision, files = CATALOG[name]
        repo = MODEL_REPOSITORIES.get(name, f"Systran/faster-whisper-{name}")
        url = f"https://huggingface.co/{repo}/resolve/{revision}"
        received = 0
        state, error = "complete", None
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(self.root).free < sum(
                size for size, _ in files.values()
            ):
                raise OSError("モデル保存先の空き容量が不足しています")
            with tempfile.TemporaryDirectory(
                prefix=".pymic-model-", suffix=".partial", dir=self.root
            ) as stage:
                payload = Path(stage) / name
                payload.mkdir()
                for filename, (size, expected) in files.items():
                    self._check_cancel()
                    digest = _digest(size, expected)
                    written = 0
                    with (
                        urlopen(f"{url}/{filename}", timeout=15) as response,
                        (payload / filename).open("wb") as stream,
                    ):
                        while chunk := response.read1(256 * 1024):
                            self._check_cancel()
                            written += len(chunk)
                            if written > size:
                                raise ValueError(
                                    f"ファイルサイズが一致しません ({filename})"
                                )
                            stream.write(chunk)
                            digest.update(chunk)
                            received += len(chunk)
                            self._update(received=received)
                    if written != size or digest.hexdigest() != expected:
                        raise ValueError(f"整合性検証に失敗しました ({filename})")
                with self._lock:
                    self._check_cancel()
                    destination = self.root / name
                    if destination.exists() or destination.is_symlink():
                        raise ValueError("保存先に同名のフォルダーがあります")
                    payload.rename(destination)
                    self._progress["state"] = "complete"
        except DownloadCancelled:
            state = "cancelled"
        except Exception as exc:
            state, error = "error", str(exc)
        if state != "complete":
            self._update(state=state, error=error)

    def _check_cancel(self):
        if self._cancel.is_set():
            raise DownloadCancelled

    def verify_catalog(self, name):
        path = self.local_model(name)
        for filename, (size, expected) in CATALOG[name][1].items():
            digest = _digest(size, expected)
            with (path / filename).open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != expected:
                raise ValueError(f"整合性検証に失敗しました ({filename})")
        return path

    def delete(self, name):
        _, files = CATALOG[name]
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise ValueError("モデル操作の完了を待ってください")
            path = self.root / name
            if not path.is_dir() or _reparse_point(path):
                raise ValueError("管理対象のモデルフォルダーがありません")
            entries = list(path.iterdir())
            if any(
                entry.name not in files or _reparse_point(entry) or not entry.is_file()
                for entry in entries
            ):
                raise ValueError("管理対象外のファイルが含まれています")
            with tempfile.TemporaryDirectory(
                prefix=".pymic-model-", suffix=".partial", dir=self.root
            ) as stage:
                path.rename(Path(stage) / name)

    def verify(self, directory, manifest):
        directory = Path(directory).resolve()
        if not self.REQUIRED.issubset(manifest):
            raise ValueError("manifest is missing required files")
        for name, expected in manifest.items():
            if Path(name).name != name or name in (".", ".."):
                raise ValueError("invalid manifest filename")
            path = directory / name
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"missing or unsafe file: {name}")
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != expected.lower():
                raise ValueError(f"integrity check failed: {name}")
        return True

    def verify_manifest_file(self, directory, manifest_file):
        with Path(manifest_file).open(encoding="utf-8") as stream:
            return self.verify(directory, json.load(stream))
