"""Batches name the ledger write that is changing them, and transactions are found by entity.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("medicine_batches", sa.Column("pending_tx_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_medicine_batches_pending_tx_id",
        "medicine_batches",
        "blockchain_transactions",
        ["pending_tx_id"],
        ["id"],
    )
    op.create_index("ix_medicine_batches_pending_tx_id", "medicine_batches", ["pending_tx_id"])
    op.create_index(
        "ix_blockchain_transactions_entity_id", "blockchain_transactions", ["entity_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_blockchain_transactions_entity_id", "blockchain_transactions")
    # Its index and foreign key go with it.
    op.drop_column("medicine_batches", "pending_tx_id")
