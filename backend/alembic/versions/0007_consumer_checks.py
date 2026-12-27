"""The buyer's check: redemptions of scratch codes, and a record of every check.

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

IS_HASH = "device_hash ~ '^[0-9a-f]{64}$'"


def upgrade() -> None:
    op.create_table(
        "redemptions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("device_hash", sa.CHAR(64), nullable=False),
        sa.Column(
            "redeemed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_redemptions"),
        sa.ForeignKeyConstraint(["unit_id"], ["medicine_units.id"], name="fk_redemptions_unit_id"),
        sa.UniqueConstraint("unit_id", name="uq_redemptions_unit_id"),
        sa.CheckConstraint(IS_HASH, name=op.f("ck_redemptions_device_hash")),
    )
    op.create_table(
        "scan_records",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=True),
        sa.Column("submitted_code", sa.String(64), nullable=False),
        sa.Column("device_hash", sa.CHAR(64), nullable=True),
        sa.Column("stage", sa.String(16), nullable=False),
        sa.Column("code_result", sa.String(16), nullable=False),
        sa.Column("result", sa.String(32), nullable=False),
        sa.Column("reference", sa.String(8), nullable=False),
        sa.Column(
            "scanned_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_scan_records"),
        # A pack that the ledger refused is removed. Its scans must not prevent that.
        sa.ForeignKeyConstraint(
            ["unit_id"],
            ["medicine_units.id"],
            name="fk_scan_records_unit_id",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint("reference", name="uq_scan_records_reference"),
        sa.CheckConstraint(IS_HASH, name=op.f("ck_scan_records_device_hash")),
        sa.CheckConstraint("stage IN ('SCAN', 'REDEEM')", name=op.f("ck_scan_records_stage")),
        sa.CheckConstraint(
            "code_result IN ('NONE', 'RIGHT', 'WRONG')", name=op.f("ck_scan_records_code_result")
        ),
        sa.CheckConstraint(
            "result IN ('READY', 'NOT_REGISTERED', 'RECORD_MISMATCH', 'RECALLED', 'TRY_LATER',"
            " 'WRONG_CODE', 'NO_SALE', 'ALREADY_CHECKED', 'ALREADY_USED', 'WAITING', 'PASSED')",
            name=op.f("ck_scan_records_result"),
        ),
    )
    op.create_index("ix_scan_records_unit_id_scanned_at", "scan_records", ["unit_id", "scanned_at"])


def downgrade() -> None:
    op.drop_table("scan_records")
    op.drop_table("redemptions")
