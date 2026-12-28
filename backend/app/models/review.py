"""What the checks of a pack gave reason to look at, and what a person decided about it.

These two tables are in PostgreSQL only: the ledger does not protect them.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAt, UuidKey


class SuspiciousActivity(UuidKey, CreatedAt, Base):
    """An alert: one rule that applied to one pack. Never removed."""

    __tablename__ = "suspicious_activities"
    __table_args__ = (
        CheckConstraint(
            "rule_code IN ('R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7', 'SCORE')", name="rule_code"
        ),
        CheckConstraint("severity IN ('HIGH', 'MEDIUM', 'LOW')", name="severity"),
        CheckConstraint(
            "(anomaly_score IS NULL) = (model_version IS NULL)", name="score_and_model"
        ),
        # A person who repeats a check adds no rows without end.
        Index(
            "uq_suspicious_activities_open",
            "unit_id",
            "rule_code",
            unique=True,
            postgresql_where=text("investigation_id IS NULL"),
        ),
    )

    # Without ON DELETE: a pack that the ledger refused is removed, but one with an alert was
    # found on the ledger, so its removal would be our mistake.
    unit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("medicine_units.id"), index=True)
    # A rule of app/detection/rules.py, or SCORE.
    rule_code: Mapped[str] = mapped_column(String(16))
    severity: Mapped[str] = mapped_column(String(8))
    # The pack's latest score while the alert is open. Empty if no model could be used.
    anomaly_score: Mapped[float | None] = mapped_column(Double)
    model_version: Mapped[str | None] = mapped_column(String(32))
    # Counts only, never a device. Empty for SCORE.
    evidence: Mapped[dict[str, int]] = mapped_column(JSONB)
    # How often the evidence was new. created_at and last_seen_at are the times of the checks
    # with the first and the latest evidence.
    times: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The case that settled it. Empty while the alert is open.
    investigation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("investigations.id"), index=True
    )


class Investigation(UuidKey, Base):
    """A case: the regulator examines one pack. It changes once, when it is closed."""

    __tablename__ = "investigations"
    __table_args__ = (
        CheckConstraint("status IN ('OPEN', 'CLOSED')", name="status"),
        CheckConstraint(
            "decision IN ('NO_COPY_FOUND', 'SUSPECTED_COPY', 'INCONCLUSIVE')", name="decision"
        ),
        # A closed case has all four, an open one none.
        CheckConstraint(
            "num_nonnulls(decision, notes, closed_by, closed_at)"
            " = CASE status WHEN 'CLOSED' THEN 4 ELSE 0 END",
            name="closed_whole",
        ),
        Index(
            "uq_investigations_open",
            "unit_id",
            unique=True,
            postgresql_where=text("status = 'OPEN'"),
        ),
        # For the last closed case of a pack. Also the index of the foreign key unit_id.
        Index(None, "unit_id", "closed_at"),
        Index(None, "status", "opened_at"),
    )

    unit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("medicine_units.id"))
    opened_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(String(16))
    decision: Mapped[str | None] = mapped_column(String(24))
    notes: Mapped[str | None] = mapped_column(Text)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    # Checks up to then are settled: the rules count only later ones.
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
