"""Sales of medicine units.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sales",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("pharmacy_id", sa.Uuid(), nullable=False),
        sa.Column("sold_by", sa.Uuid(), nullable=False),
        sa.Column(
            "sold_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_sales"),
        sa.ForeignKeyConstraint(["unit_id"], ["medicine_units.id"], name="fk_sales_unit_id"),
        sa.ForeignKeyConstraint(["pharmacy_id"], ["organisations.id"], name="fk_sales_pharmacy_id"),
        sa.ForeignKeyConstraint(["sold_by"], ["users.id"], name="fk_sales_sold_by"),
        sa.UniqueConstraint("unit_id", name="uq_sales_unit_id"),
    )
    op.create_index("ix_sales_pharmacy_id_sold_at", "sales", ["pharmacy_id", "sold_at"])
    op.create_index("ix_sales_sold_by", "sales", ["sold_by"])


def downgrade() -> None:
    op.drop_table("sales")
