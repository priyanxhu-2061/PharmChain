"""Medicines and their batches: the readable record whose hash is on the ledger."""

import uuid
from datetime import date

from sqlalchemy import CHAR, CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UuidKey


class Medicine(UuidKey, Base):
    __tablename__ = "medicines"
    # The unique constraint starts with manufacturer_id, so it is that foreign key's index too.
    __table_args__ = (UniqueConstraint("manufacturer_id", "code"),)

    manufacturer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id"))
    code: Mapped[str] = mapped_column(String(64))
    brand_name: Mapped[str] = mapped_column(String(200))
    generic_name: Mapped[str] = mapped_column(String(200), index=True)
    strength: Mapped[str] = mapped_column(String(64))
    dosage_form: Mapped[str] = mapped_column(String(64))


class MedicineBatch(UuidKey, Base):
    __tablename__ = "medicine_batches"
    # The unique constraint is also the index of medicine_id.
    __table_args__ = (
        UniqueConstraint("medicine_id", "batch_no"),
        CheckConstraint("expiry_date > manufacture_date", name="expiry_after_manufacture"),
    )

    medicine_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("medicines.id"))
    batch_no: Mapped[str] = mapped_column(String(64))
    manufacture_date: Mapped[date]
    expiry_date: Mapped[date] = mapped_column(index=True)
    data_hash: Mapped[str] = mapped_column(CHAR(64))
    # The ledger write that is changing this batch and is not settled yet (services/ledger.py).
    pending_tx_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("blockchain_transactions.id"), index=True
    )
