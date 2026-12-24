"""Shipments and the units in them.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "shipments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("from_org_id", sa.Uuid(), nullable=False),
        sa.Column("to_org_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_reason", sa.String(500), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_shipments"),
        sa.ForeignKeyConstraint(
            ["from_org_id"], ["organisations.id"], name="fk_shipments_from_org_id"
        ),
        sa.ForeignKeyConstraint(["to_org_id"], ["organisations.id"], name="fk_shipments_to_org_id"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_shipments_created_by"),
        sa.CheckConstraint(
            "status IN ('OPEN', 'ACCEPTED', 'REJECTED', 'CANCELLED')",
            name=op.f("ck_shipments_status"),
        ),
        sa.CheckConstraint("from_org_id <> to_org_id", name=op.f("ck_shipments_two_organisations")),
    )
    op.create_index("ix_shipments_from_org_id", "shipments", ["from_org_id"])
    op.create_index("ix_shipments_to_org_id_status", "shipments", ["to_org_id", "status"])
    op.create_index("ix_shipments_created_by", "shipments", ["created_by"])
    op.create_table(
        "shipment_items",
        sa.Column("shipment_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("shipment_id", "unit_id", name="pk_shipment_items"),
        sa.ForeignKeyConstraint(
            ["shipment_id"], ["shipments.id"], name="fk_shipment_items_shipment_id"
        ),
        sa.ForeignKeyConstraint(
            ["unit_id"], ["medicine_units.id"], name="fk_shipment_items_unit_id"
        ),
    )
    op.create_index("ix_shipment_items_unit_id", "shipment_items", ["unit_id"])


def downgrade() -> None:
    op.drop_table("shipment_items")
    op.drop_table("shipments")
