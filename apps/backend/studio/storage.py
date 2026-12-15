"""Filesystem layout. Uploaded names are display data, never path components."""

import fcntl
import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import time
from typing import BinaryIO
from uuid import UUID

from fastapi import HTTPException

from .config import settings
from .db import Asset

SUFFIXES = {
    ".mp4",
    ".mov",
    ".m4v",
    ".webm",
    ".mkv",
    ".avi",
    ".mp3",
    ".wav",
    ".flac",
    ".ogg",
    ".oga",
    ".ogv",
    ".opus",
    ".aac",
    ".aiff",
    ".aif",
    ".m4a",
}


def root() -> Path:
    base = settings.media_root.resolve()
    base.mkdir(parents=True, exist_ok=True)
    return base


def path_for(folder: str, key: UUID, suffix: str) -> Path:
    if suffix not in SUFFIXES | {".jpg"}:
        raise ValueError("Invalid file type")
    directory = root() / folder
    directory.mkdir(exist_ok=True)
    target = directory / f"{key}{suffix}"
    if directory.is_symlink() or target.is_symlink():
        raise ValueError("Unsafe media path")
    return target


def original(asset: Asset) -> Path:
    return path_for("sources", asset.id, Path(asset.name).suffix.lower())


def poster(key: UUID) -> Path:
    return path_for("thumbnails", key, ".jpg")


def output(key: UUID) -> Path:
    return path_for("exports", key, ".mp4")


def usage() -> int:
    total = 0
    for file in root().rglob("*"):
        try:
            if file.is_file() and not file.is_symlink():
                total += file.stat().st_size
        except FileNotFoundError:
            continue
    return total


@contextmanager
def locked_storage() -> Iterator[None]:
    with (root() / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def store(asset: Asset, stream: BinaryIO, size: int) -> None:
    if size <= 0 or size > settings.max_upload:
        raise HTTPException(413, "File is empty or exceeds the upload limit.")
    digest = hashlib.sha256()
    with locked_storage():
        if size + usage() > settings.storage_limit:
            raise HTTPException(507, "Not enough library storage.")
        with NamedTemporaryFile(dir=root(), suffix=".upload", delete=False) as temporary:
            stage = Path(temporary.name)
            try:
                while chunk := stream.read(1024**2):
                    if temporary.tell() + len(chunk) > size:
                        raise HTTPException(413, "Invalid file length.")
                    digest.update(chunk)
                    temporary.write(chunk)
                asset.size = temporary.tell()
                asset.sha256 = digest.hexdigest()
                if asset.size != size:
                    raise HTTPException(400, "Incomplete upload.")
                temporary.close()
                stage.replace(original(asset))
            finally:
                stage.unlink(missing_ok=True)


def clean_staging() -> None:
    """Only abandoned scratch files are disposable. Never expire originals or finished cuts."""
    if not settings.retention_days:
        return
    threshold = time() - settings.retention_days * 86400
    for pattern in ("*.upload", "exports/tmp*/render.mp4"):
        for path in root().glob(pattern):
            if (
                path.resolve().is_relative_to(root())
                and path.is_file()
                and not path.is_symlink()
                and path.stat().st_mtime < threshold
            ):
                path.unlink(missing_ok=True)
