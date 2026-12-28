"""The one-off migration, and the database role it makes for the API, seed and reconcile."""

from datetime import timedelta

import httpx
import pytest
from conftest import EMPTY_THE_TABLES, TEST_DATABASE_URL, FakeLedger, browser, log_in, refusal
from sqlalchemy import func, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session
from test_batches import BATCHES, body, key
from test_effects import scanned_then_refused
from test_reconcile import redeem

from app import migrate, reconcile, seed
from app.core.config import get_settings
from app.core.db import get_engine
from app.core.errors import ApiError
from app.main import create_app
from app.models import (
    AuditLog,
    Base,
    BlockchainTransaction,
    Medicine,
    MedicineBatch,
    MedicineUnit,
    Redemption,
    ScanRecord,
)
from app.services import ledger as service
from app.services import verification


@pytest.fixture
def role_engine(engine, monkeypatch, tmp_path):
    """The migration as app.sh runs it, then the application connected as the ordinary role."""
    password = tmp_path / "app-password"
    password.write_text("a-password-for-the-test\n")
    monkeypatch.setenv("APP_DATABASE_PASSWORD_FILE", str(password))
    get_settings.cache_clear()
    migrate.main()
    url = make_url(TEST_DATABASE_URL).set(username=migrate.ROLE)
    monkeypatch.setenv("DATABASE_URL", url.render_as_string())
    get_settings.cache_clear()
    get_engine.cache_clear()
    yield get_engine()
    get_engine().dispose()
    get_engine.cache_clear()
    monkeypatch.undo()
    get_settings.cache_clear()
    with engine.begin() as connection:
        connection.execute(EMPTY_THE_TABLES)


def test_every_table_has_its_privileges_listed():
    assert set(migrate.GRANTS) == set(Base.metadata.tables)


def test_the_role_stores_no_plain_password_and_has_no_special_power(role_engine, engine):
    with engine.connect() as owner:
        stored = owner.scalar(
            text("SELECT rolpassword FROM pg_authid WHERE rolname = :name"), {"name": migrate.ROLE}
        )
        assert stored.startswith("SCRAM-SHA-256$")
        flags = owner.execute(
            text(
                "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls"
                " FROM pg_roles WHERE rolname = :name"
            ),
            {"name": migrate.ROLE},
        ).one()
        assert not any(flags)


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE x (y int)",
        "CREATE TEMPORARY TABLE x (y int)",
        "CREATE SCHEMA x",
        "ALTER TABLE users ADD COLUMN x int",
        "DROP TABLE users",
        "UPDATE audit_logs SET action = action",
        "DELETE FROM audit_logs",
        "TRUNCATE audit_logs",
        "DELETE FROM users",
        "UPDATE medicines SET code = code",
        "UPDATE medicine_batches SET data_hash = data_hash",
        "UPDATE unit_groups SET size = size",
        "UPDATE medicine_units SET data_hash = data_hash",
        "UPDATE medicine_units SET unit_code = unit_code",
        "UPDATE scratch_verifiers SET verifier = verifier",
        "SELECT key_version FROM scratch_verifiers",
        "UPDATE pepper_versions SET check_value = check_value",
        "DELETE FROM pepper_versions",
        "UPDATE shipments SET to_org_id = to_org_id",
        "UPDATE shipments SET note = note",
        "UPDATE shipment_items SET unit_id = unit_id",
        "UPDATE sales SET unit_id = unit_id",
        "UPDATE recalls SET reason = reason",
        "UPDATE recalls SET batch_id = batch_id",
        "UPDATE redemptions SET device_hash = device_hash",
        "UPDATE scan_records SET result = result",
        "DELETE FROM scan_records",
        "TRUNCATE scan_records",
        "DELETE FROM suspicious_activities",
        "UPDATE suspicious_activities SET created_at = created_at",
        "UPDATE suspicious_activities SET unit_id = unit_id",
        "UPDATE suspicious_activities SET severity = severity",
        "DELETE FROM investigations",
        "UPDATE investigations SET unit_id = unit_id",
        "UPDATE investigations SET opened_by = opened_by",
        "SELECT * FROM alembic_version",
    ],
)
def test_the_role_cannot(role_engine, statement):
    with role_engine.connect() as connection, pytest.raises(ProgrammingError) as refused:
        connection.execute(text(statement))
    assert refused.value.orig.sqlstate == "42501"  # insufficient privilege


def test_the_role_can_do_everything_the_application_does(role_engine, engine):
    """Seed, login, users, medicines, batches, units, shipments, sales, redemptions, scans,
    recalls, stock, history, reconcile: a missing grant fails one."""
    app = create_app()
    ledger = FakeLedger()
    app.state.gateway = ledger.client()
    with Session(role_engine) as session:
        passwords = dict(seed.seed(session))
    client = browser(app)
    email = "admin@manufacturer.medishield.example"
    assert log_in(client, email, passwords[email]).status_code == 200

    made = client.post(
        "/api/v1/users", json={"email": "c@x.example", "password": "a-long-password"}
    )
    assert made.status_code == 201
    change = client.patch(f"/api/v1/users/{made.json()['id']}", json={"isActive": False})
    assert change.status_code == 200
    change = client.patch(
        f"/api/v1/users/{made.json()['id']}", json={"password": "another-long-password"}
    )
    assert change.status_code == 200
    medicine = client.post(
        "/api/v1/medicines",
        json={
            "code": "PCM",
            "brandName": "Calmol",
            "genericName": "Paracetamol",
            "strength": "500 mg",
            "dosageForm": "tablet",
        },
    )
    assert medicine.status_code == 201
    with Session(role_engine) as session:
        medicine_id = session.scalar(select(Medicine.id))
    batch = client.post(BATCHES, json=body(medicine_id), headers=key())
    assert batch.status_code == 201
    units = f"{BATCHES}/{batch.json()['id']}/units"
    made = client.post(units, json={"count": 2}, headers=key())
    assert made.status_code == 201
    receiver = browser(app)
    email = "admin@distributor.medishield.example"
    assert log_in(receiver, email, passwords[email]).status_code == 200
    send = {"toMsp": "DistributorMSP", "unitCodes": made.json()["unitCodes"]}
    # Rejected, shipped again, accepted; then a refused one, which is removed again.
    first = client.post("/api/v1/shipments", json=send, headers=key())
    assert first.status_code == 201
    rejected = receiver.post(
        f"/api/v1/shipments/{first.json()['id']}/reject", json={"reason": "r"}, headers=key()
    )
    assert rejected.status_code == 200
    ledger.answer = refusal(409, "RECALLED")  # removed again
    assert client.post("/api/v1/shipments", json=send, headers=key()).status_code == 409
    ledger.answer = ledger.succeed
    second = client.post("/api/v1/shipments", json=send, headers=key())
    accept = f"/api/v1/shipments/{second.json()['id']}/accept"
    assert receiver.post(accept, headers=key()).status_code == 200
    assert receiver.get(f"/api/v1/shipments/{second.json()['id']}").status_code == 200
    assert receiver.get("/api/v1/shipments").status_code == 200

    # On to the pharmacy, which sells one pack; a refused sale is removed again.
    pharmacy = browser(app)
    email = "admin@pharmacy.medishield.example"
    assert log_in(pharmacy, email, passwords[email]).status_code == 200
    onward = receiver.post("/api/v1/shipments", json=send | {"toMsp": "PharmacyMSP"}, headers=key())
    accept = f"/api/v1/shipments/{onward.json()['id']}/accept"
    assert pharmacy.post(accept, headers=key()).status_code == 200
    first, other = made.json()["unitCodes"]
    sold = pharmacy.post("/api/v1/sales", json={"unitCode": first}, headers=key())
    assert sold.status_code == 201
    ledger.answer = refusal(409, "RECALLED")
    refused = pharmacy.post("/api/v1/sales", json={"unitCode": other}, headers=key())
    assert refused.status_code == 409
    # The buyer's check: a refused redemption is removed again, the next one stays.
    with Session(role_engine) as session:
        sold_id = session.scalar(select(MedicineUnit.id).where(MedicineUnit.unit_code == first))
        with pytest.raises(ApiError):
            redeem(session, ledger.client(), sold_id, first)
        assert session.scalar(select(func.count()).select_from(Redemption)) == 0
        ledger.answer = ledger.succeed
        assert redeem(session, ledger.client(), sold_id, first).status == "COMMITTED"
        scan = ScanRecord(
            unit_id=sold_id, submitted_code=first, stage="REDEEM", code_result="RIGHT",
            result="PASSED", device_hash="a" * 64, reference="ABCD2345",
        )  # fmt: skip
        session.add(scan)
        session.commit()
        assert scan.id > 0 and scan.scanned_at is not None
        check = verification.LabelCheck("READY", unit_code=first, unit_id=sold_id)
        assert verification.store(
            session, check, "d" * 43, stage="SCAN", code_result="NONE", result="READY"
        )
    assert pharmacy.get("/api/v1/sales").status_code == 200
    assert pharmacy.get("/api/v1/units").status_code == 200
    entry = {"txId": "t", "timestamp": "2026-12-01T10:00:00Z", "unit": {}}
    entry["unit"] = {"batchId": batch.json()["id"], "dataHash": "0" * 64, "ownerMsp": "PharmacyMSP",
                     "status": "SOLD", "currentShipmentId": ""}  # fmt: skip
    ledger.answer = lambda call: httpx.Response(200, json={"result": [entry], "txId": None})
    assert pharmacy.get(f"/api/v1/units/{first}/history").status_code == 200
    ledger.answer = ledger.succeed
    # A recall that is rejected, and a refused one, which is removed again.
    with Session(role_engine) as session:
        recalled = str(session.scalar(select(MedicineBatch.id)))
    recall = {"batchId": recalled, "reason": "r"}
    asked = client.post("/api/v1/recalls", json=recall, headers=key())
    assert asked.status_code == 201
    regulator = browser(app)
    email = "admin@regulator.medishield.example"
    assert log_in(regulator, email, passwords[email]).status_code == 200
    decision = f"/api/v1/recalls/{asked.json()['id']}/reject"
    assert regulator.post(decision, json={"reason": "r"}, headers=key()).status_code == 200
    ledger.answer = refusal(409, "INVALID_STATE")
    assert client.post("/api/v1/recalls", json=recall, headers=key()).status_code == 409
    ledger.answer = ledger.succeed
    assert regulator.get("/api/v1/recalls").status_code == 200
    # Removed again, although one was scanned. The database empties unit_id, not this role.
    ledger.answer = scanned_then_refused(role_engine, ledger)
    assert client.post(units, json={"count": 2}, headers=key()).status_code == 409
    with Session(role_engine) as session:
        assert session.scalar(select(func.count()).select_from(MedicineUnit)) == 2
        scanned = select(ScanRecord.unit_id).where(ScanRecord.reference == "WXYZ6789")
        assert session.scalars(scanned).all() == [None]
    ledger.answer = refusal(409, "ALREADY_EXISTS")  # the batch is deleted again
    assert client.post(BATCHES, json=body(medicine_id, "B-2"), headers=key()).status_code == 409
    assert client.get(BATCHES).status_code == 200

    # A batch whose outcome nobody learned, settled by reconcile and then found on the ledger.
    ledger.answer = refusal(504, "COMMIT_UNKNOWN")
    lost = client.post(BATCHES, json=body(medicine_id, "B-3"), headers=key())
    assert lost.status_code == 202
    mine = BlockchainTransaction.entity_id == lost.json()["id"]
    with engine.begin() as owner:  # only to make the row old enough
        owner.execute(
            update(BlockchainTransaction)
            .where(mine)
            .values(created_at=func.now() - timedelta(minutes=6))
        )
    ledger.answer = refusal(404, "NOT_FOUND")
    with Session(role_engine) as session:
        assert reconcile.reconcile(session, ledger.client()) == 0
        row = session.scalar(select(BlockchainTransaction).where(mine))
        assert (row.status, row.error_code) == ("FAILED", "NOT_ON_LEDGER")
        service.mark_for_operator(session, row.id, "tx-found")
        assert row.error_code == "OPERATOR_CHECK_NEEDED"  # read again after the commit

    # A batch and its units locked for a change; every settled write above has released its own.
    with Session(role_engine) as session:
        batch_id = session.scalar(select(MedicineBatch.id))
        row_id = session.scalar(select(BlockchainTransaction.id))
        service.take(session, MedicineBatch, [batch_id], row_id)
        service.take(session, MedicineUnit, session.scalars(select(MedicineUnit.id)).all(), row_id)

    with Session(role_engine) as session:
        assert session.scalar(select(func.count()).select_from(AuditLog)) > 0


def test_the_role_can_raise_an_alert_and_close_a_case(role_engine, engine):
    """The statements of Phase 6, on no rows: only the privilege is asked for."""
    with role_engine.connect() as connection:
        for statement in (
            "UPDATE suspicious_activities SET times = 2, last_seen_at = now(), evidence = '{}',"
            " anomaly_score = 0.5, model_version = 'v', investigation_id = NULL",
            "UPDATE investigations SET status = 'CLOSED', decision = 'INCONCLUSIVE', notes = 'n',"
            " closed_by = NULL, closed_at = now()",
            "SELECT * FROM investigations FOR UPDATE",
            "INSERT INTO suspicious_activities SELECT * FROM suspicious_activities",
            "INSERT INTO investigations SELECT * FROM investigations",
        ):
            connection.execute(text(statement))


def test_running_it_again_changes_no_privilege(role_engine, engine, monkeypatch):
    def privileges() -> list:
        with engine.connect() as owner:
            return owner.execute(
                text(
                    "SELECT table_name, privilege_type FROM information_schema.role_table_grants"
                    " WHERE grantee = :name ORDER BY 1, 2"
                ),
                {"name": migrate.ROLE},
            ).all()

    before = privileges()
    monkeypatch.setenv("DATABASE_URL", TEST_DATABASE_URL)
    get_settings.cache_clear()
    migrate.main()
    assert privileges() == before


def test_a_password_file_is_put_into_the_url(monkeypatch, tmp_path):
    file = tmp_path / "password"
    file.write_text("from-the-file\n")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://someone@db:5432/medishield")
    monkeypatch.setenv("DATABASE_PASSWORD_FILE", str(file))
    get_settings.cache_clear()
    url = get_settings().url()
    get_settings.cache_clear()
    assert url.password == "from-the-file"
    assert "from-the-file" not in str(url)


def test_a_missing_password_file_stops_with_its_name(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PASSWORD_FILE", str(tmp_path / "none"))
    get_settings.cache_clear()
    with pytest.raises(SystemExit, match="DATABASE_PASSWORD_FILE"):
        get_settings().url()
    get_settings.cache_clear()
