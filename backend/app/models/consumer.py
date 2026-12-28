"""The buyer's check of a pack: the one use of its scratch code, and a record of every check.

No name, address or place is kept. A device is known only by the hash of a secret that it made, but
that hash is in every check: it links all packs checked in one browser, with the times.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    CHAR,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

# SHA-256 in lower-case hexadecimal.
IS_HASH = "device_hash ~ '^[0-9a-f]{64}$'"


class Redemption(Base):
    """The one use of a pack's scratch code."""

    __tablename__ = "redemptions"
    __table_args__ = (CheckConstraint(IS_HASH, name="device_hash"),)

    # The ID of the ledger write that records it (blockchain_transactions), so that a refused
    # write removes this row and no other.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    # One use for each pack. The constraint is also the index of the foreign key.
    unit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("medicine_units.id"), unique=True)
    # Of the device that used the code, so that it is recognised when it asks again.
    device_hash: Mapped[str] = mapped_column(CHAR(64))
    # When it was entered here, which is before the ledger had it.
    redeemed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ScanRecord(Base):
    """One check of a label or of a scratch code. Added and read, never changed or removed."""

    __tablename__ = "scan_records"
    __table_args__ = (
        CheckConstraint(IS_HASH, name="device_hash"),
        CheckConstraint("stage IN ('SCAN', 'REDEEM')", name="stage"),
        CheckConstraint("code_result IN ('NONE', 'RIGHT', 'WRONG')", name="code_result"),
        # What the buyer was told. READY: the label is right, and the code is asked for.
        CheckConstraint(
            "result IN ('READY', 'NOT_REGISTERED', 'RECORD_MISMATCH', 'RECALLED', 'TRY_LATER',"
            " 'WRONG_CODE', 'NO_SALE', 'ALREADY_CHECKED', 'ALREADY_USED', 'WAITING', 'PASSED')",
            name="result",
        ),
        # Also the index of the foreign key unit_id.
        Index(None, "unit_id", "scanned_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    # Empty for a signed label of a pack that we do not know. The database also empties it when
    # a pack that the ledger refused is removed: its label may have been scanned before that.
    unit_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("medicine_units.id", ondelete="SET NULL")
    )
    # The unit code that the label names. Never a scratch code, not even a wrong one.
    submitted_code: Mapped[str] = mapped_column(String(64))
    device_hash: Mapped[str | None] = mapped_column(CHAR(64))
    stage: Mapped[str] = mapped_column(String(16))
    # NONE: no code was compared.
    code_result: Mapped[str] = mapped_column(String(16))
    result: Mapped[str] = mapped_column(String(32))
    # Random, for the buyer to quote. The ID would show how many checks are made.
    reference: Mapped[str] = mapped_column(String(8), unique=True)
    scanned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
