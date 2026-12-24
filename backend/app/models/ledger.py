"""One row for each transaction the API sends to Fabric."""

import uuid

from sqlalchemy import CHAR, CheckConstraint, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAt, UuidKey


class BlockchainTransaction(UuidKey, CreatedAt, Base):
    __tablename__ = "blockchain_transactions"
    __table_args__ = (
        CheckConstraint("status IN ('PENDING', 'COMMITTED', 'FAILED')", name="status"),
        # Reconciliation looks for old PENDING rows.
        Index(None, "status", "created_at"),
    )

    tx_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    function_name: Mapped[str] = mapped_column(String(64))
    # Not a foreign key: the row stays when a refused batch is deleted.
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    idempotency_key: Mapped[uuid.UUID] = mapped_column(unique=True)
    # SHA-256 of the request, to notice one key reused for a different request.
    request_hash: Mapped[str] = mapped_column(CHAR(64))
    status: Mapped[str] = mapped_column(String(12))
    error_code: Mapped[str | None] = mapped_column(String(48))
