"""Clone detection: alerts from the buyers' checks, and the regulator's cases.

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "investigations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("opened_by", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("decision", sa.String(24), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "opened_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("closed_by", sa.Uuid(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_investigations"),
        sa.ForeignKeyConstraint(
            ["unit_id"], ["medicine_units.id"], name="fk_investigations_unit_id"
        ),
        sa.ForeignKeyConstraint(["opened_by"], ["users.id"], name="fk_investigations_opened_by"),
        sa.ForeignKeyConstraint(["closed_by"], ["users.id"], name="fk_investigations_closed_by"),
        sa.CheckConstraint("status IN ('OPEN', 'CLOSED')", name=op.f("ck_investigations_status")),
        sa.CheckConstraint(
            "decision IN ('NO_COPY_FOUND', 'SUSPECTED_COPY', 'INCONCLUSIVE')",
            name=op.f("ck_investigations_decision"),
        ),
        # A closed case has all four, an open one none.
        sa.CheckConstraint(
            "num_nonnulls(decision, notes, closed_by, closed_at)"
            " = CASE status WHEN 'CLOSED' THEN 4 ELSE 0 END",
            name=op.f("ck_investigations_closed_whole"),
        ),
    )
    op.create_index(
        "uq_investigations_open",
        "investigations",
        ["unit_id"],
        unique=True,
        postgresql_where=sa.text("status = 'OPEN'"),
    )
    # The first is also the index of the foreign key unit_id: a partial one would not do.
    op.create_index(
        "ix_investigations_unit_id_closed_at", "investigations", ["unit_id", "closed_at"]
    )
    op.create_index("ix_investigations_status_opened_at", "investigations", ["status", "opened_at"])
    op.create_index("ix_investigations_opened_by", "investigations", ["opened_by"])
    op.create_index("ix_investigations_closed_by", "investigations", ["closed_by"])

    op.create_table(
        "suspicious_activities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("rule_code", sa.String(16), nullable=False),
        sa.Column("severity", sa.String(8), nullable=False),
        sa.Column("anomaly_score", sa.Double(), nullable=True),
        sa.Column("model_version", sa.String(32), nullable=True),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column("times", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("investigation_id", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_suspicious_activities"),
        # Neither has ON DELETE. A pack that the ledger refused is removed, but it was never found
        # on the ledger, so it was never judged and has no alert (services/alerts.py).
        sa.ForeignKeyConstraint(
            ["unit_id"], ["medicine_units.id"], name="fk_suspicious_activities_unit_id"
        ),
        sa.ForeignKeyConstraint(
            ["investigation_id"],
            ["investigations.id"],
            name="fk_suspicious_activities_investigation_id",
        ),
        sa.CheckConstraint(
            "rule_code IN ('R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7', 'SCORE')",
            name=op.f("ck_suspicious_activities_rule_code"),
        ),
        sa.CheckConstraint(
            "severity IN ('HIGH', 'MEDIUM', 'LOW')", name=op.f("ck_suspicious_activities_severity")
        ),
        sa.CheckConstraint(
            "(anomaly_score IS NULL) = (model_version IS NULL)",
            name=op.f("ck_suspicious_activities_score_and_model"),
        ),
    )
    op.create_index(
        "uq_suspicious_activities_open",
        "suspicious_activities",
        ["unit_id", "rule_code"],
        unique=True,
        postgresql_where=sa.text("investigation_id IS NULL"),
    )
    op.create_index("ix_suspicious_activities_unit_id", "suspicious_activities", ["unit_id"])
    op.create_index(
        "ix_suspicious_activities_investigation_id", "suspicious_activities", ["investigation_id"]
    )


def downgrade() -> None:
    op.drop_table("suspicious_activities")
    op.drop_table("investigations")
