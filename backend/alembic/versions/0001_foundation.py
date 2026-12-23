"""Login, organisations, medicines, batches, ledger transactions and the audit log.

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def uuid_key() -> sa.Column:
    return sa.Column("id", sa.Uuid(), primary_key=True)


def created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def text_column(name: str, length: int, **options) -> sa.Column:
    options.setdefault("nullable", False)
    return sa.Column(name, sa.String(length), **options)


def upgrade() -> None:
    roles = op.create_table(
        "roles",
        sa.Column("id", sa.SmallInteger(), primary_key=True, autoincrement=False),
        text_column("name", 32),
        sa.UniqueConstraint("name", name="uq_roles_name"),
    )
    # The same names as the contract's roles.
    op.bulk_insert(
        roles,
        [
            {"id": 1, "name": "REGULATOR"},
            {"id": 2, "name": "MANUFACTURER"},
            {"id": 3, "name": "DISTRIBUTOR"},
            {"id": 4, "name": "PHARMACY"},
        ],
    )

    op.create_table(
        "organisations",
        uuid_key(),
        text_column("name", 200),
        sa.Column("role_id", sa.SmallInteger(), nullable=False),
        text_column("msp_id", 64),
        text_column("licence_no", 64),
        sa.Column("address", sa.Text(), nullable=False),
        text_column("contact_email", 254),
        created_at(),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], name="fk_organisations_role_id"),
        sa.UniqueConstraint("msp_id", name="uq_organisations_msp_id"),
        sa.UniqueConstraint("licence_no", name="uq_organisations_licence_no"),
    )
    op.create_index("ix_organisations_role_id", "organisations", ["role_id"])

    op.create_table(
        "users",
        uuid_key(),
        sa.Column("organisation_id", sa.Uuid(), nullable=False),
        text_column("email", 254),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("is_admin", sa.Boolean(), server_default=sa.false(), nullable=False),
        created_at(),
        sa.ForeignKeyConstraint(
            ["organisation_id"], ["organisations.id"], name="fk_users_organisation_id"
        ),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_users_email_lower_case")),
    )
    op.create_index("ix_users_organisation_id", "users", ["organisation_id"])

    op.create_table(
        "medicines",
        uuid_key(),
        sa.Column("manufacturer_id", sa.Uuid(), nullable=False),
        text_column("code", 64),
        text_column("brand_name", 200),
        text_column("generic_name", 200),
        text_column("strength", 64),
        text_column("dosage_form", 64),
        sa.ForeignKeyConstraint(
            ["manufacturer_id"], ["organisations.id"], name="fk_medicines_manufacturer_id"
        ),
        sa.UniqueConstraint("manufacturer_id", "code", name="uq_medicines_manufacturer_id_code"),
    )
    op.create_index("ix_medicines_generic_name", "medicines", ["generic_name"])

    op.create_table(
        "medicine_batches",
        uuid_key(),
        sa.Column("medicine_id", sa.Uuid(), nullable=False),
        text_column("batch_no", 64),
        sa.Column("manufacture_date", sa.Date(), nullable=False),
        sa.Column("expiry_date", sa.Date(), nullable=False),
        sa.Column("data_hash", sa.CHAR(64), nullable=False),
        sa.ForeignKeyConstraint(
            ["medicine_id"], ["medicines.id"], name="fk_medicine_batches_medicine_id"
        ),
        sa.UniqueConstraint(
            "medicine_id", "batch_no", name="uq_medicine_batches_medicine_id_batch_no"
        ),
        sa.CheckConstraint(
            "expiry_date > manufacture_date",
            name=op.f("ck_medicine_batches_expiry_after_manufacture"),
        ),
    )
    op.create_index("ix_medicine_batches_expiry_date", "medicine_batches", ["expiry_date"])

    op.create_table(
        "blockchain_transactions",
        uuid_key(),
        text_column("tx_id", 64, nullable=True),
        text_column("function_name", 64),
        text_column("entity_type", 32),
        text_column("entity_id", 64),
        sa.Column("idempotency_key", sa.Uuid(), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        text_column("status", 12),
        text_column("error_code", 48, nullable=True),
        created_at(),
        sa.UniqueConstraint("tx_id", name="uq_blockchain_transactions_tx_id"),
        sa.UniqueConstraint("idempotency_key", name="uq_blockchain_transactions_idempotency_key"),
        sa.CheckConstraint(
            "status IN ('PENDING', 'COMMITTED', 'FAILED')",
            name=op.f("ck_blockchain_transactions_status"),
        ),
    )
    op.create_index(
        "ix_blockchain_transactions_status_created_at",
        "blockchain_transactions",
        ["status", "created_at"],
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        text_column("action", 64),
        text_column("entity_type", 32),
        text_column("entity_id", 64),
        created_at(),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_audit_logs_user_id"),
    )
    op.create_index("ix_audit_logs_user_id_created_at", "audit_logs", ["user_id", "created_at"])


def downgrade() -> None:
    # Children before parents. Their indexes go with them.
    for table in [
        "audit_logs",
        "blockchain_transactions",
        "medicine_batches",
        "medicines",
        "users",
        "organisations",
        "roles",
    ]:
        op.drop_table(table)
