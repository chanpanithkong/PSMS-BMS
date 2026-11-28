"""File storage abstraction. Local persistent volume now; an S3-compatible backend can implement the same
interface (put/get/exists) without changes to callers. Files are never exposed by public URL (SRS §7.1)."""
import hashlib
import os
import uuid
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings


class StorageBackend(Protocol):
    def put(self, data: bytes, suffix: str = "") -> str: ...
    def get(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        if ".." in key or key.startswith(("/", "\\")):
            raise ValueError("Invalid storage key")
        return self.root / key

    def put(self, data: bytes, suffix: str = "") -> str:
        key = f"{uuid.uuid4().hex[:2]}/{uuid.uuid4().hex}{suffix}"
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        return key

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def delete(self, key: str) -> None:
        """Only for files with a retention limit (expired report exports); postings' files are never deleted."""
        self._path(key).unlink(missing_ok=True)


_backend: StorageBackend | None = None


def storage() -> StorageBackend:
    global _backend
    if _backend is None:
        _backend = LocalStorage(get_settings().file_storage_path)
    return _backend


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


ALLOWED_SIGNATURES = {
    "application/pdf": [b"%PDF-"],
    "image/jpeg": [b"\xff\xd8\xff"],
    "image/png": [b"\x89PNG\r\n\x1a\n"],
}
EXTENSIONS = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png",
              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx"}


def sniff_content_type(data: bytes) -> str | None:
    for ctype, sigs in ALLOWED_SIGNATURES.items():
        if any(data.startswith(s) for s in sigs):
            return ctype
    return None
