"""Medicine units (packs), registered in groups, and what checks their scratch codes."""

import uuid
from datetime import datetime

from sqlalchemy import CHAR, DateTime, ForeignKey, Index, LargeBinary, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAt, UuidKey


class UnitGroup(UuidKey, CreatedAt, Base):
    """The units of one request, which one ledger transaction registers: all of them or none."""

    __tablename__ = "unit_groups"

    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("medicine_batches.id"), index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    size: Mapped[int] = mapped_column(SmallInteger)


class MedicineUnit(UuidKey, Base):
    __tablename__ = "medicine_units"
    # Also the index of the foreign key owner_id_cache.
    __table_args__ = (Index(None, "owner_id_cache", "status_cache"),)

    # The ID on the ledger and on the label.
    unit_code: Mapped[str] = mapped_column(String(32), unique=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("medicine_batches.id"), index=True)
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("unit_groups.id"), index=True)
    data_hash: Mapped[str] = mapped_column(CHAR(64))
    # Copies for stock search. The ledger decides who owns a unit and what may be done with it.
    owner_id_cache: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id"))
    status_cache: Mapped[str] = mapped_column(String(20))
    # When the copies last followed a committed change. Empty until the unit is on the ledger.
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The ledger write that is changing this unit and is not settled yet (services/ledger.py).
    pending_tx_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("blockchain_transactions.id"), index=True
    )


class PepperVersion(Base):
    """Which pepper made the verifiers. Never the pepper itself (core/codes.py)."""

    __tablename__ = "pepper_versions"

    version: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    check_value: Mapped[bytes] = mapped_column(LargeBinary)


class ScratchVerifier(Base):
    __tablename__ = "scratch_verifiers"

    unit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("medicine_units.id"), primary_key=True)
    verifier: Mapped[bytes] = mapped_column(LargeBinary)
    key_version: Mapped[int] = mapped_column(
        SmallInteger, ForeignKey("pepper_versions.version"), index=True
    )
