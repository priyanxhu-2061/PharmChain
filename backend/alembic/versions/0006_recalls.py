"""Recalls of batches.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "recalls",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by_org", sa.Uuid(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "requested_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_reason", sa.String(500), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_recalls"),
        sa.ForeignKeyConstraint(["batch_id"], ["medicine_batches.id"], name="fk_recalls_batch_id"),
        sa.ForeignKeyConstraint(
            ["requested_by_org"], ["organisations.id"], name="fk_recalls_requested_by_org"
        ),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"], name="fk_recalls_requested_by"),
        sa.CheckConstraint(
            "status IN ('OPEN', 'APPROVED', 'REJECTED')", name=op.f("ck_recalls_status")
        ),
    )
    op.create_index("ix_recalls_batch_id_status", "recalls", ["batch_id", "status"])
    op.create_index("ix_recalls_requested_by_org", "recalls", ["requested_by_org"])
    op.create_index("ix_recalls_requested_by", "recalls", ["requested_by"])


def downgrade() -> None:
    op.drop_table("recalls")
