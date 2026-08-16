"""Generic repository base (BACKEND_ARCHITECTURE.md §6 — Repository Pattern).

Provides the CRUD every per-aggregate repository needs; subclasses add only
domain-specific queries beyond get/create/delete. Repositories never
`commit()` — they `flush()` so generated ids/defaults are available to the
caller, and leave transaction boundaries to the service layer
(BACKEND_ARCHITECTURE.md §7), which may need to span more than one
repository in a single transaction.
"""

from __future__ import annotations

from typing import Generic, TypeVar

from sqlalchemy.orm import Session

from app.db.base import Base

ModelType = TypeVar("ModelType", bound=Base)


class BaseRepository(Generic[ModelType]):
    """Generic data-access operations bound to one SQLAlchemy model.

    Attributes:
        model: The ORM model class this repository manages. Set on each
            subclass, e.g. `model = User`.
    """

    model: type[ModelType]

    def __init__(self, db: Session) -> None:
        """Bind this repository to a request-scoped session.

        Args:
            db: An open SQLAlchemy session (from `app.db.session.get_db`).
        """
        self.db = db

    def get_by_id(self, entity_id: int) -> ModelType | None:
        """Fetch one row by internal primary key.

        Args:
            entity_id: The internal `id` (BIGINT) of the row.

        Returns:
            The matching instance, or None if no row has that id.
        """
        return self.db.get(self.model, entity_id)

    def create(self, instance: ModelType) -> ModelType:
        """Persist a new, already-constructed model instance.

        Args:
            instance: An unsaved ORM instance (not yet added to the session).

        Returns:
            The same instance, refreshed with any server-generated defaults
            (id, uuid, created_at, ...).
        """
        self.db.add(instance)
        self.db.flush()
        self.db.refresh(instance)
        return instance

    def delete(self, instance: ModelType) -> None:
        """Delete a row.

        Args:
            instance: A previously loaded ORM instance to remove.
        """
        self.db.delete(instance)
        self.db.flush()
