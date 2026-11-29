"""Portable locations and integrity checks for explicitly supplied models."""

import hashlib
import json
from pathlib import Path
import sys


def application_directory():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def portable_path(path, base=None):
    base = Path(base or application_directory()).resolve()
    path = Path(path).resolve()
    try:
        return str(path.relative_to(base))
    except ValueError:
        return str(path)


def resolve_path(path, base=None):
    base = Path(base or application_directory()).resolve()
    path = Path(path)
    return (base / path).resolve() if not path.is_absolute() else path.resolve()


class ModelManager:
    """Validate a model against an explicitly supplied SHA-256 manifest.

    Manifest entries are flat filenames mapped to hexadecimal SHA-256 digests.
    This component never downloads or moves files.
    """

    REQUIRED = frozenset(("model.bin", "config.json", "tokenizer.json"))

    def __init__(self, root=None):
        self.root = (
            Path(root) if root is not None else application_directory() / "models"
        )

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
