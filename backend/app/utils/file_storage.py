"""Local-filesystem file storage backend (Module 19).

Only `local` is implemented — the project's tech stack is local-filesystem
storage only (no S3/cloud). `storage_key` is always a random UUID-derived
filename, never the client-supplied original filename, so a malicious
filename (path traversal, `../../etc/passwd`, embedded null bytes) can
never influence where a file is written or overwrite another file —
the original filename is preserved only as display metadata
(`File.original_filename`), never used as a path component.
"""

from __future__ import annotations

import hashlib
import uuid as uuid_pkg
from pathlib import Path

from app.core.config import Settings
from app.core.exceptions import ValidationError


class LocalFileStorage:
    def __init__(self, *, settings: Settings) -> None:
        self._settings = settings
        self._upload_dir = Path(settings.LOCAL_UPLOAD_DIR)
        self._upload_dir.mkdir(parents=True, exist_ok=True)

    def validate(self, *, original_filename: str, content_length: int) -> str:
        """Validate extension + size; return the validated lowercase extension.

        Raises:
            ValidationError: If the extension isn't allow-listed or the
                file exceeds `MAX_UPLOAD_SIZE_MB`.
        """
        suffix = Path(original_filename).suffix.lower()
        if suffix not in self._settings.ALLOWED_UPLOAD_EXTENSIONS:
            allowed = ", ".join(self._settings.ALLOWED_UPLOAD_EXTENSIONS)
            raise ValidationError(f"File type '{suffix}' is not allowed. Allowed types: {allowed}")

        max_bytes = self._settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
        if content_length > max_bytes:
            raise ValidationError(f"File exceeds the {self._settings.MAX_UPLOAD_SIZE_MB}MB upload limit")
        return suffix

    def save(self, *, content: bytes, original_filename: str) -> tuple[str, str]:
        """Write file content to disk under a random name.

        Args:
            content: The raw file bytes.
            original_filename: The client-supplied filename — used only to
                derive the extension, never as part of the storage path.

        Returns:
            A tuple of (storage_key, sha256_hex_checksum). `storage_key` is
            the filename under `LOCAL_UPLOAD_DIR` — the only value ever
            used to locate the file again.
        """
        suffix = self.validate(original_filename=original_filename, content_length=len(content))
        storage_key = f"{uuid_pkg.uuid4().hex}{suffix}"
        path = self._upload_dir / storage_key
        path.write_bytes(content)
        checksum = hashlib.sha256(content).hexdigest()
        return storage_key, checksum

    def path_for(self, storage_key: str) -> Path:
        """Resolve a stored file's path, rejecting any attempt to escape the upload dir."""
        candidate = (self._upload_dir / storage_key).resolve()
        if self._upload_dir.resolve() not in candidate.parents and candidate != self._upload_dir.resolve():
            raise ValidationError("Invalid file reference")
        return candidate
