import uuid as uuid_pkg
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column


class PKMixin:
    """Internal surrogate PK. Fast for joins/indexes; never exposed externally.

    Plain `autoincrement=True` (the implicit default for a single-column
    integer primary key) — MySQL's `AUTO_INCREMENT` is what this renders
    to. Earlier (PostgreSQL-era) revisions of this mixin used an explicit
    `Identity(always=True)` construct to get `GENERATED ALWAYS AS IDENTITY`
    DDL instead of a legacy `SERIAL` sequence; `Identity()` has no MySQL
    dialect rendering at all (MySQL has no SQL-standard IDENTITY concept),
    so it was removed as part of the PostgreSQL -> MySQL migration
    (docs/DATABASE_DESIGN.md's MySQL Migration Notes section) rather than
    kept as dead, non-portable code.
    """

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)


class PublicIdMixin:
    """External-facing identifier used in API responses/URLs instead of `id`,
    so sequential integer ids are never exposed (mitigates ID-guessing across
    patients/doctors — see ARCHITECTURE.md §5/§14).

    `sqlalchemy.Uuid` (not `sqlalchemy.dialects.postgresql.UUID`) — the
    dialect-agnostic SQLAlchemy 2.0 type, added specifically for
    cross-backend UUID columns. On PostgreSQL it renders the native `UUID`
    type; on MySQL (no native UUID type) it renders `CHAR(32)` storing the
    hex digest, with `as_uuid=True` still giving Python-side `uuid.UUID`
    objects on both backends — the ORM/service/schema layers never see the
    difference. The Python-side `default=uuid_pkg.uuid4` (not a
    `server_default`) means UUID generation was already portable before
    this migration; only the column *type* needed to change.
    """

    uuid: Mapped[uuid_pkg.UUID] = mapped_column(Uuid(as_uuid=True), unique=True, nullable=False, default=uuid_pkg.uuid4)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.current_timestamp(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        nullable=False,
    )
