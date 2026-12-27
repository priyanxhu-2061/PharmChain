"""The constraints of design section 9, checked in PostgreSQL itself."""

import uuid
from datetime import date

import pytest
from alembic import command
from sqlalchemy import insert, inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.models import (
    AuditLog,
    BlockchainTransaction,
    Medicine,
    MedicineBatch,
    MedicineUnit,
    Organisation,
    Redemption,
    Role,
    ScanRecord,
    UnitGroup,
    User,
)

TABLES = {
    "roles",
    "organisations",
    "users",
    "medicines",
    "medicine_batches",
    "blockchain_transactions",
    "audit_logs",
    "unit_groups",
    "medicine_units",
    "scratch_verifiers",
    "pepper_versions",
    "shipments",
    "shipment_items",
    "sales",
    "recalls",
    "redemptions",
    "scan_records",
}


def add(db, row):
    db.add(row)
    db.flush()
    return row


def refused(db, row, constraint: str):
    """The database refuses the row, and for this reason only."""
    with pytest.raises(IntegrityError) as error, db.begin_nested():
        add(db, row)
    assert error.value.orig.diag.constraint_name == constraint


def organisation(db, msp_id="ManufacturerMSP") -> Organisation:
    role_id = db.scalar(select(Role.id).where(Role.name == "MANUFACTURER"))
    return add(
        db,
        Organisation(
            name="Example Pharma",
            role_id=role_id,
            msp_id=msp_id,
            licence_no=f"LIC-{msp_id}",
            address="1 Example Road",
            contact_email="contact@example.example",
        ),
    )


def medicine(db, manufacturer, code="PCM500") -> Medicine:
    return Medicine(
        manufacturer_id=manufacturer.id,
        code=code,
        brand_name="Calmol",
        generic_name="Paracetamol",
        strength="500 mg",
        dosage_form="Tablet",
    )


def batch(of: Medicine, **changes) -> MedicineBatch:
    values = {
        "medicine_id": of.id,
        "batch_no": "B1",
        "manufacture_date": date(2026, 1, 1),
        "expiry_date": date(2028, 1, 1),
        "data_hash": "0" * 64,
    }
    return MedicineBatch(**values | changes)


def transaction(**changes) -> BlockchainTransaction:
    values = {
        "function_name": "RegisterMedicineBatch",
        "entity_type": "batch",
        "entity_id": str(uuid.uuid4()),
        "idempotency_key": uuid.uuid4(),
        "request_hash": "0" * 64,
        "status": "PENDING",
    }
    return BlockchainTransaction(**values | changes)


def user(org, email) -> User:
    return User(organisation_id=org.id, email=email, password_hash="not-a-real-hash")


def unit(db) -> MedicineUnit:
    org = organisation(db)
    of = add(db, batch(add(db, medicine(db, org))))
    maker = add(db, user(org, "a@example.example"))
    group = add(db, UnitGroup(batch_id=of.id, created_by=maker.id, size=1))
    return add(
        db,
        MedicineUnit(
            unit_code="U1",
            batch_id=of.id,
            group_id=group.id,
            data_hash="0" * 64,
            owner_id_cache=org.id,
            status_cache="SOLD",
        ),
    )


def redemption(of: MedicineUnit, **changes) -> Redemption:
    values = {"id": uuid.uuid4(), "unit_id": of.id, "device_hash": "a" * 64}
    return Redemption(**values | changes)


def scan(**changes) -> ScanRecord:
    values = {
        "submitted_code": "U1",
        "stage": "SCAN",
        "code_result": "NONE",
        "result": "READY",
        "reference": uuid.uuid4().hex[:8],
    }
    return ScanRecord(**values | changes)


def test_migration_inserts_the_four_roles(db):
    names = db.scalars(select(Role.name).order_by(Role.id)).all()
    assert names == ["REGULATOR", "MANUFACTURER", "DISTRIBUTOR", "PHARMACY"]


@pytest.mark.parametrize("expiry", [date(2026, 1, 1), date(2025, 12, 31)])
def test_expiry_must_follow_manufacture(db, expiry):
    of = add(db, medicine(db, organisation(db)))
    refused(db, batch(of, expiry_date=expiry), "ck_medicine_batches_expiry_after_manufacture")


def test_batch_number_is_unique_per_medicine(db):
    org = organisation(db)
    first, second = add(db, medicine(db, org)), add(db, medicine(db, org, code="IBU200"))
    add(db, batch(first))
    add(db, batch(second))  # the same number for another medicine is fine
    refused(db, batch(first), "uq_medicine_batches_medicine_id_batch_no")


def test_medicine_code_is_unique_per_manufacturer(db):
    first, second = organisation(db), organisation(db, "OtherMSP")
    add(db, medicine(db, first))
    add(db, medicine(db, second))
    refused(db, medicine(db, first), "uq_medicines_manufacturer_id_code")


def test_email_is_unique_whatever_its_letter_case(db):
    org = organisation(db)
    stored = add(db, user(org, "Admin@Example.example"))
    assert stored.email == "admin@example.example"
    refused(db, user(org, "ADMIN@example.EXAMPLE"), "uq_users_email")


def test_the_database_refuses_an_email_with_capitals(db):
    # Written past the models, so that only the database can stop it.
    org = organisation(db)
    with pytest.raises(IntegrityError) as error, db.begin_nested():
        db.execute(
            insert(User.__table__).values(
                organisation_id=org.id, email="Admin@example.example", password_hash="x"
            )
        )
    assert error.value.orig.diag.constraint_name == "ck_users_email_lower_case"


def test_a_new_user_is_active_and_not_an_admin(db):
    stored = add(db, user(organisation(db), "a@example.example"))
    db.refresh(stored)
    assert (stored.is_active, stored.is_admin) == (True, False)


def test_idempotency_key_is_unique(db):
    key = uuid.uuid4()
    add(db, transaction(idempotency_key=key))
    refused(db, transaction(idempotency_key=key), "uq_blockchain_transactions_idempotency_key")


def test_tx_id_is_unique_but_may_be_empty(db):
    add(db, transaction())
    add(db, transaction())  # two rows without a transaction ID
    add(db, transaction(tx_id="abc", status="COMMITTED"))
    refused(db, transaction(tx_id="abc"), "uq_blockchain_transactions_tx_id")


def test_transaction_status_is_one_of_three(db):
    for status in ["PENDING", "COMMITTED", "FAILED"]:
        add(db, transaction(status=status))
    refused(db, transaction(status="DONE"), "ck_blockchain_transactions_status")


def test_audit_entry_needs_no_user(db):
    entry = add(db, AuditLog(action="seed", entity_type="organisation", entity_id="1"))
    assert entry.id > 0 and entry.created_at.tzinfo is not None


def test_a_unit_is_redeemed_once(db):
    of = unit(db)
    stored = add(db, redemption(of))
    assert stored.redeemed_at.tzinfo is not None
    refused(db, redemption(of, device_hash="b" * 64), "uq_redemptions_unit_id")


# Too short, a capital, not hexadecimal, a line break at the end.
NOT_HASHES = ["a" * 63, "A" * 64, "g" * 64, "a" * 63 + "\n"]


@pytest.mark.parametrize("wrong", NOT_HASHES)
def test_a_device_hash_is_64_lower_case_hexadecimal_characters(db, wrong):
    refused(db, redemption(unit(db), device_hash=wrong), "ck_redemptions_device_hash")
    refused(db, scan(device_hash=wrong), "ck_scan_records_device_hash")


def test_a_scan_needs_neither_a_known_unit_nor_a_device(db):
    first = add(db, scan())
    second = add(db, scan(unit_id=unit(db).id, device_hash="a" * 64))
    assert second.id > first.id > 0
    assert first.scanned_at.tzinfo is not None
    refused(db, scan(reference=first.reference), "uq_scan_records_reference")
    refused(db, scan(unit_id=uuid.uuid4()), "fk_scan_records_unit_id")


@pytest.mark.parametrize(
    "column, allowed",
    [
        ("stage", ["SCAN", "REDEEM"]),
        ("code_result", ["NONE", "RIGHT", "WRONG"]),
        (
            "result",
            ["READY", "NOT_REGISTERED", "RECORD_MISMATCH", "RECALLED", "TRY_LATER", "WRONG_CODE",
             "NO_SALE", "ALREADY_CHECKED", "ALREADY_USED", "WAITING", "PASSED"],
        ),
    ],
)  # fmt: skip
def test_a_scan_takes_only_the_words_of_the_design(db, column, allowed):
    for word in allowed:
        add(db, scan(**{column: word}))
    refused(db, scan(**{column: "OTHER"}), f"ck_scan_records_{column}")


def test_scans_are_found_by_unit_and_time(engine):
    indexes = inspect(engine).get_indexes("scan_records")
    assert ["unit_id", "scanned_at"] in [each["column_names"] for each in indexes]


def test_every_foreign_key_has_an_index(engine):
    # A foreign key is covered when its columns are the first columns of some index.
    query = text("""
        SELECT c.conrelid::regclass::text || '.' || c.conname,
               EXISTS (
                   SELECT 1 FROM pg_index i
                   WHERE i.indrelid = c.conrelid AND i.indpred IS NULL
                     AND (i.indkey::int2[])[0:cardinality(c.conkey) - 1] @> c.conkey
               )
        FROM pg_constraint c
        WHERE c.contype = 'f' AND c.connamespace = 'public'::regnamespace
    """)
    with engine.connect() as connection:
        keys = dict(connection.execute(query).all())
    assert len(keys) == 27  # so that the check cannot pass by finding nothing
    assert [name for name, indexed in keys.items() if not indexed] == []


def test_a_batch_names_only_a_transaction_that_exists(db):
    of = add(db, medicine(db, organisation(db)))
    row = add(db, transaction())
    add(db, batch(of, pending_tx_id=row.id))
    refused(
        db,
        batch(of, batch_no="B2", pending_tx_id=uuid.uuid4()),
        "fk_medicine_batches_pending_tx_id",
    )


def test_transactions_are_found_by_entity(engine):
    indexes = inspect(engine).get_indexes("blockchain_transactions")
    assert ["entity_id"] in [each["column_names"] for each in indexes]


def test_models_and_migration_agree(engine, alembic_config):
    command.check(alembic_config)  # raises if "alembic revision" would find a difference


def test_the_migration_keeps_the_batches_that_are_there(engine, alembic_config):
    """From the Phase 3 schema, with rows in it, up and down again. A batch whose registration is
    not settled is locked by it."""
    names = "id, medicine_id, batch_no, manufacture_date, expiry_date, data_hash"
    older = {
        "medicine_batches": names,
        "medicines": "*",
        "organisations": "*",
        "blockchain_transactions": "*",
    }

    def rows(connection) -> dict:
        return {
            table: connection.execute(text(f"SELECT {columns} FROM {table} ORDER BY id")).all()
            for table, columns in older.items()
        }

    command.downgrade(alembic_config, "0001")
    try:
        with engine.begin() as connection:
            connection.execute(
                text(f"""
                WITH org AS (
                    INSERT INTO organisations
                        (id, name, role_id, msp_id, licence_no, address, contact_email)
                    VALUES (gen_random_uuid(), 'n', 2, 'KeptMSP', 'l', 'a', 'c') RETURNING id
                ), made AS (
                    INSERT INTO medicines
                    SELECT gen_random_uuid(), id, 'c', 'b', 'g', 's', 'd' FROM org RETURNING id
                )
                INSERT INTO medicine_batches ({names})
                SELECT gen_random_uuid(), id, status, '2026-01-01', '2028-01-01', repeat('0', 64)
                FROM made, (VALUES ('PENDING'), ('COMMITTED')) AS wanted (status)""")
            )
            connection.execute(
                text("""
                INSERT INTO blockchain_transactions
                    (id, function_name, entity_type, entity_id, idempotency_key, request_hash,
                     status)
                SELECT gen_random_uuid(), 'RegisterMedicineBatch', 'medicine_batch', id::text,
                       gen_random_uuid(), repeat('0', 64), batch_no
                FROM medicine_batches""")
            )
            before = rows(connection)
        command.upgrade(alembic_config, "head")
        with engine.connect() as connection:
            assert [len(kept) for kept in before.values()] == [2, 1, 1, 2]
            assert rows(connection) == before
            locks = connection.execute(
                text(
                    "SELECT b.batch_no, t.entity_id = b.id::text FROM medicine_batches b"
                    " LEFT JOIN blockchain_transactions t ON t.id = b.pending_tx_id"
                )
            ).all()
            assert sorted(locks) == [("COMMITTED", None), ("PENDING", True)]
        command.downgrade(alembic_config, "0001")
        with engine.connect() as connection:
            assert rows(connection) == before
    finally:
        command.upgrade(alembic_config, "head")
        with engine.begin() as connection:
            connection.execute(text("TRUNCATE organisations, blockchain_transactions CASCADE"))


def test_downgrade_removes_everything_and_upgrade_restores_it(engine, alembic_config):
    command.downgrade(alembic_config, "base")
    try:
        assert set(inspect(engine).get_table_names()) == {"alembic_version"}
    finally:
        command.upgrade(alembic_config, "head")
    assert set(inspect(engine).get_table_names()) == TABLES | {"alembic_version"}
