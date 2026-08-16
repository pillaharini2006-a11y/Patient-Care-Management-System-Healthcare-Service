"""Unit test for `AppointmentRepository.exists_overlapping`'s naive/aware
datetime handling — a real bug found via live-MySQL AI-tool verification
(Module 18/20 revision), not caught by any mocked-service test before now
since every one of those mocks `exists_overlapping` itself rather than
exercising its body.

A mocked `db.execute()` is enough to reproduce this specific bug: it never
depended on real SQL, only on the Python-side comparison loop receiving a
naive `existing_start` (exactly what pymysql returns for a MySQL
`DATETIME` column) against an always-aware `starts_at` parameter.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

from app.repositories.appointment_repository import AppointmentRepository


def _repo_with_existing_row(*, existing_start: datetime, existing_duration: int) -> AppointmentRepository:
    db = MagicMock()
    db.execute.return_value = [(existing_start, existing_duration)]
    return AppointmentRepository(db)


class TestExistsOverlappingNaiveAwareHandling:
    def test_naive_existing_start_from_mysql_does_not_raise(self) -> None:
        """This is the exact shape pymysql returns for a MySQL `DATETIME`
        column: no tzinfo at all, even though the value is UTC by
        convention. Comparing it against the always-aware `starts_at` this
        method receives must not raise `TypeError: can't compare
        offset-naive and offset-aware datetimes`."""
        existing_start = datetime(2026, 8, 1, 10, 0, 0)  # naive, as MySQL returns it
        repo = _repo_with_existing_row(existing_start=existing_start, existing_duration=30)

        starts_at = datetime(2026, 8, 1, 10, 15, 0, tzinfo=timezone.utc)  # aware, as callers always pass
        ends_at = starts_at + timedelta(minutes=30)

        result = repo.exists_overlapping(doctor_id=1, starts_at=starts_at, ends_at=ends_at)

        assert result is True  # 10:00-10:30 does overlap 10:15-10:45

    def test_naive_existing_start_correctly_reports_no_overlap(self) -> None:
        existing_start = datetime(2026, 8, 1, 8, 0, 0)  # naive
        repo = _repo_with_existing_row(existing_start=existing_start, existing_duration=30)

        starts_at = datetime(2026, 8, 1, 10, 0, 0, tzinfo=timezone.utc)  # aware, no overlap with 8:00-8:30
        ends_at = starts_at + timedelta(minutes=30)

        result = repo.exists_overlapping(doctor_id=1, starts_at=starts_at, ends_at=ends_at)

        assert result is False

    def test_already_aware_existing_start_still_works(self) -> None:
        """If a future SQLAlchemy/driver upgrade ever starts returning
        aware datetimes for MySQL DATETIME columns, this method must keep
        working rather than double-applying a timezone."""
        existing_start = datetime(2026, 8, 1, 10, 0, 0, tzinfo=timezone.utc)  # already aware
        repo = _repo_with_existing_row(existing_start=existing_start, existing_duration=30)

        starts_at = datetime(2026, 8, 1, 10, 15, 0, tzinfo=timezone.utc)
        ends_at = starts_at + timedelta(minutes=30)

        result = repo.exists_overlapping(doctor_id=1, starts_at=starts_at, ends_at=ends_at)

        assert result is True
