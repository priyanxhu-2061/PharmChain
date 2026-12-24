"""Units in groups, the verifiers of their scratch codes, and which pepper made those.

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pepper_versions",
        sa.Column("version", sa.SmallInteger(), autoincrement=False, nullable=False),
        sa.Column("check_value", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint("version", name="pk_pepper_versions"),
    )
    op.create_table(
        "unit_groups",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("size", sa.SmallInteger(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_unit_groups"),
        sa.ForeignKeyConstraint(
            ["batch_id"], ["medicine_batches.id"], name="fk_unit_groups_batch_id"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_unit_groups_created_by"),
    )
    op.create_index("ix_unit_groups_batch_id", "unit_groups", ["batch_id"])
    op.create_index("ix_unit_groups_created_by", "unit_groups", ["created_by"])
    op.create_table(
        "medicine_units",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("unit_code", sa.String(32), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("data_hash", sa.CHAR(64), nullable=False),
        sa.Column("owner_id_cache", sa.Uuid(), nullable=False),
        sa.Column("status_cache", sa.String(20), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pending_tx_id", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_medicine_units"),
        sa.UniqueConstraint("unit_code", name="uq_medicine_units_unit_code"),
        sa.ForeignKeyConstraint(
            ["batch_id"], ["medicine_batches.id"], name="fk_medicine_units_batch_id"
        ),
        sa.ForeignKeyConstraint(
            ["group_id"], ["unit_groups.id"], name="fk_medicine_units_group_id"
        ),
        sa.ForeignKeyConstraint(
            ["owner_id_cache"], ["organisations.id"], name="fk_medicine_units_owner_id_cache"
        ),
        sa.ForeignKeyConstraint(
            ["pending_tx_id"],
            ["blockchain_transactions.id"],
            name="fk_medicine_units_pending_tx_id",
        ),
    )
    op.create_index("ix_medicine_units_batch_id", "medicine_units", ["batch_id"])
    op.create_index("ix_medicine_units_group_id", "medicine_units", ["group_id"])
    op.create_index("ix_medicine_units_pending_tx_id", "medicine_units", ["pending_tx_id"])
    op.create_index(
        "ix_medicine_units_owner_id_cache_status_cache",
        "medicine_units",
        ["owner_id_cache", "status_cache"],
    )
    op.create_table(
        "scratch_verifiers",
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("verifier", sa.LargeBinary(), nullable=False),
        sa.Column("key_version", sa.SmallInteger(), nullable=False),
        sa.PrimaryKeyConstraint("unit_id", name="pk_scratch_verifiers"),
        sa.ForeignKeyConstraint(
            ["unit_id"], ["medicine_units.id"], name="fk_scratch_verifiers_unit_id"
        ),
        sa.ForeignKeyConstraint(
            ["key_version"], ["pepper_versions.version"], name="fk_scratch_verifiers_key_version"
        ),
    )
    op.create_index("ix_scratch_verifiers_key_version", "scratch_verifiers", ["key_version"])


def downgrade() -> None:
    op.drop_table("scratch_verifiers")
    op.drop_table("medicine_units")
    op.drop_table("unit_groups")
    op.drop_table("pepper_versions")
