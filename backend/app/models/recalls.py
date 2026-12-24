"""Recalls of batches: asked for by the manufacturer or the regulator, decided by the regulator."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UuidKey


class Recall(UuidKey, Base):
    __tablename__ = "recalls"
    __table_args__ = (
        # As on the ledger (chaincode/src/recall.ts).
        CheckConstraint("status IN ('OPEN', 'APPROVED', 'REJECTED')", name="status"),
        # Also the index of the foreign key batch_id.
        Index(None, "batch_id", "status"),
    )

    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("medicine_batches.id"))
    requested_by_org: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id"), index=True)
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    # Why it was asked for. Its hash is on the ledger.
    reason: Mapped[str] = mapped_column(String(500))
    # A copy of the ledger's, for lists and reading. The contract enforces a recall.
    status: Mapped[str] = mapped_column(String(16))
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # When the decision was settled here, which may be long after the ledger took it.
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Why the request was rejected. Its hash is on the ledger. An approval has no reason.
    decision_reason: Mapped[str | None] = mapped_column(String(500))
