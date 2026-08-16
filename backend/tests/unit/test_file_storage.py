"""Unit tests for LocalFileStorage (Module 19) — real filesystem I/O against
a temp directory (pytest's `tmp_path`), no mocking needed."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.exceptions import ValidationError
from app.utils.file_storage import LocalFileStorage


@pytest.fixture
def storage(tmp_path: Path) -> LocalFileStorage:
    settings = Settings(
        SECRET_KEY="test-secret-key-for-unit-tests-only-not-for-production-use",
        LOCAL_UPLOAD_DIR=str(tmp_path / "uploads"),
        MAX_UPLOAD_SIZE_MB=1,
        ALLOWED_UPLOAD_EXTENSIONS=[".pdf", ".jpg"],
    )
    return LocalFileStorage(settings=settings)


class TestValidate:
    def test_rejects_a_disallowed_extension(self, storage: LocalFileStorage) -> None:
        with pytest.raises(ValidationError):
            storage.validate(original_filename="malware.exe", content_length=100)

    def test_rejects_a_file_over_the_size_limit(self, storage: LocalFileStorage) -> None:
        with pytest.raises(ValidationError):
            storage.validate(original_filename="a.pdf", content_length=2 * 1024 * 1024)

    def test_accepts_an_allowed_extension_within_the_size_limit(self, storage: LocalFileStorage) -> None:
        suffix = storage.validate(original_filename="report.PDF", content_length=100)
        assert suffix == ".pdf"


class TestSave:
    def test_writes_the_file_and_returns_a_random_storage_key(self, storage: LocalFileStorage) -> None:
        storage_key, checksum = storage.save(content=b"hello world", original_filename="notes.pdf")

        assert storage_key.endswith(".pdf")
        assert storage_key != "notes.pdf"  # never the original filename
        assert len(checksum) == 64  # sha256 hex digest

        saved_path = storage.path_for(storage_key)
        assert saved_path.read_bytes() == b"hello world"

    def test_rejects_a_disallowed_extension_on_save(self, storage: LocalFileStorage) -> None:
        with pytest.raises(ValidationError):
            storage.save(content=b"data", original_filename="script.exe")


class TestPathTraversalDefense:
    def test_rejects_a_storage_key_that_escapes_the_upload_dir(self, storage: LocalFileStorage) -> None:
        with pytest.raises(ValidationError):
            storage.path_for("../../etc/passwd")
