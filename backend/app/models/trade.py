"""Shipments of medicine units between organisations."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAt, UuidKey


class Shipment(UuidKey, CreatedAt, Base):
    __tablename__ = "shipments"
    __table_args__ = (
        # As on the ledger (chaincode/src/shipment.ts).
        CheckConstraint("status IN ('OPEN', 'ACCEPTED', 'REJECTED', 'CANCELLED')", name="status"),
        CheckConstraint("from_org_id <> to_org_id", name="two_organisations"),
        # Also the index of the foreign key to_org_id.
        Index(None, "to_org_id", "status"),
    )

    from_org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id"), index=True)
    to_org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id"))
    # A copy of the ledger's, for lists. The contract decides what may still be done.
    status: Mapped[str] = mapped_column(String(16))
    note: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    # When the decision was settled here, which may be long after the ledger took it.
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Why it was rejected or cancelled. Its hash is on the ledger.
    decision_reason: Mapped[str | None] = mapped_column(String(500))


class ShipmentItem(Base):
    __tablename__ = "shipment_items"

    # The primary key is also the index of shipment_id.
    shipment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shipments.id"), primary_key=True)
    unit_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("medicine_units.id"), primary_key=True, index=True
    )
