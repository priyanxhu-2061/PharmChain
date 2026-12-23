import uuid
from contextlib import nullcontext
from datetime import timedelta

import httpx
import jwt
import pytest
from conftest import browser, log_in, make_user, refusal
from sqlalchemy import func, select, update
from test_batches import body, key, make_medicine

from app import reconcile
from app.core import security
from app.core.db import get_engine
from app.models import BlockchainTransaction, MedicineBatch, Organisation

MAKER = "clerk@manufacturer.medishield.example"
REGULATOR = "clerk@regulator.medishield.example"
UNKNOWN = refusal(504, "COMMIT_UNKNOWN")


@pytest.fixture
def world(app, db, ledger, monkeypatch, capsys):
    """Signed-in users, and the command run on the test's session and the fake gateways."""
    maker = make_user(db, MAKER)
    make_user(db, REGULATOR, "RegulatorMSP", "REGULATOR")
    make_user(db, "clerk@pharmacy.medishield.example", "PharmacyMSP", "PHARMACY")
    medicine_id = make_medicine(db, maker.organisation_id).id
    monkeypatch.setattr(reconcile, "Session", lambda engine: nullcontext(db))
    monkeypatch.setattr(reconcile, "GatewayClient", ledger.client)

    class World:
        def pending_batch(self, batch_no: str = "B-1", minutes: int = 6) -> MedicineBatch:
            client = browser(app)
            log_in(client, MAKER)
            ledger.answer = UNKNOWN
            response = client.post(
                "/api/v1/batches", json=body(medicine_id, batch_no), headers=key()
            )
            assert response.status_code == 202
            self.age(response.json()["id"], minutes)
            return db.get(MedicineBatch, uuid.UUID(response.json()["id"]))

        def pending_change(self, action: str, msp_id: str = "PharmacyMSP") -> str:
            client = browser(app)
            log_in(client, REGULATOR)
            target = str(db.scalar(select(Organisation.id).where(Organisation.msp_id == msp_id)))
            ledger.answer = UNKNOWN
            response = client.post(f"/api/v1/organisations/{target}/{action}", headers=key())
            assert response.status_code == 202
            self.age(target, 6)
            return target

        def age(self, entity_id: str, minutes: int) -> None:
            db.execute(
                update(BlockchainTransaction)
                .where(BlockchainTransaction.entity_id == entity_id)
                .values(created_at=func.now() - timedelta(minutes=minutes))
            )
            db.commit()

        def run(self, answer=None) -> tuple[int, str]:
            ledger.calls.clear()
            ledger.answer = answer or ledger.succeed
            capsys.readouterr()
            code = reconcile.main()
            return code, capsys.readouterr().out

        def row(self, entity) -> BlockchainTransaction:
            entity_id = str(getattr(entity, "id", entity))
            return db.scalar(
                select(BlockchainTransaction)
                .where(BlockchainTransaction.entity_id == entity_id)
                .execution_options(populate_existing=True)
            )

        def batches(self) -> list[uuid.UUID]:
            return db.scalars(select(MedicineBatch.id)).all()

    return World()


def on_ledger(data_hash: str):
    return lambda call: httpx.Response(200, json={"result": {"dataHash": data_hash}, "txId": None})


def ids_only(output: str) -> None:
    for text in ["Calmol", "B-1", "medishield.example", "eyJ"]:
        assert text not in output


def test_a_batch_on_the_ledger_with_the_same_hash_is_committed(world, ledger):
    batch = world.pending_batch()
    batch_id, data_hash = batch.id, batch.data_hash
    code, output = world.run(on_ledger(data_hash))
    assert code == 0
    assert world.row(batch_id).status == "COMMITTED" and world.batches() == [batch_id]
    (call,) = ledger.calls
    assert (call.msp_id, call.operation, call.args) == (
        "ManufacturerMSP", "GetBatch", {"batchId": str(batch_id)},
    )  # fmt: skip
    assert str(batch_id) in output and "COMMITTED" in output and data_hash not in output
    ids_only(output)


def test_an_old_batch_that_is_not_on_the_ledger_is_removed(world):
    batch_id = world.pending_batch().id
    code, output = world.run(refusal(404, "NOT_FOUND"))
    assert code == 0
    row = world.row(batch_id)
    assert (row.status, row.error_code) == ("FAILED", "NOT_ON_LEDGER")
    assert world.batches() == []
    assert str(batch_id) in output and "FAILED" in output
    ids_only(output)


def test_a_different_hash_is_reported_and_changes_nothing(world):
    batch_id = world.pending_batch().id
    code, output = world.run(on_ledger("0" * 64))
    assert code == 1
    assert world.row(batch_id).status == "PENDING" and world.batches() == [batch_id]
    assert str(batch_id) in output and "MISMATCH" in output
    ids_only(output)


def test_newer_rows_are_left_alone(world, ledger):
    batch_id = world.pending_batch(minutes=4).id
    code, _ = world.run(refusal(404, "NOT_FOUND"))
    assert code == 0 and ledger.calls == []
    assert world.row(batch_id).status == "PENDING" and world.batches() == [batch_id]


def test_with_nothing_pending_it_succeeds(world, ledger):
    assert world.run()[0] == 0 and ledger.calls == []


@pytest.mark.parametrize(
    "action, ledger_status, outcome",
    [
        ("approve", "APPROVED", "COMMITTED"),
        ("approve", "SUSPENDED", "FAILED"),
        ("approve", "PENDING", "FAILED"),
        ("suspend", "SUSPENDED", "COMMITTED"),
        ("suspend", "APPROVED", "FAILED"),
    ],
)
def test_a_status_change_is_settled_from_the_status(world, ledger, action, ledger_status, outcome):
    target = world.pending_change(action)
    code, output = world.run(
        lambda call: httpx.Response(200, json={"result": {"status": ledger_status}, "txId": None})
    )
    assert code == 0
    assert world.row(target).status == outcome
    (call,) = ledger.calls
    assert (call.msp_id, call.operation, call.args) == (
        "RegulatorMSP", "GetOrganisation", {"mspId": "PharmacyMSP"},
    )  # fmt: skip
    assert target in output and outcome in output


def stopped(call):
    raise httpx.ConnectError("refused")


@pytest.mark.parametrize("failing", [stopped, refusal(403, "ORG_NOT_APPROVED")])
def test_one_organisation_failing_does_not_stop_the_others(world, ledger, failing):
    batch_id = world.pending_batch().id
    world.age(str(batch_id), 10)  # the oldest, so it comes first
    target = world.pending_change("approve")

    def answer(call):
        if call.msp_id == "ManufacturerMSP":
            return failing(call)
        return ledger.succeed(call)

    code, output = world.run(answer)
    assert code == 1
    assert world.row(batch_id).status == "PENDING" and world.batches() == [batch_id]
    assert world.row(target).status == "COMMITTED"
    assert str(batch_id) in output and target in output


def test_a_row_settled_meanwhile_is_not_overwritten(world, db):
    batch_id = world.pending_batch().id

    def request_finishes_first(call):
        db.execute(update(BlockchainTransaction).values(status="COMMITTED"))
        db.commit()
        return refusal(404, "NOT_FOUND")(call)

    assert world.run(request_finishes_first)[0] == 0
    assert world.row(batch_id).status == "COMMITTED" and world.batches() == [batch_id]


def test_no_connection_is_held_while_the_gateway_is_asked(live, capsys, monkeypatch):
    app, fake, db = live
    make_user(db, REGULATOR, "RegulatorMSP", "REGULATOR")
    make_user(db, "clerk@pharmacy.medishield.example", "PharmacyMSP", "PHARMACY")
    target = str(db.scalar(select(Organisation.id).where(Organisation.msp_id == "PharmacyMSP")))
    db.rollback()  # the test's own session must hold no connection
    client = browser(app)
    log_in(client, REGULATOR)
    in_use = []

    def look(answer):
        def looked(call):
            in_use.append(get_engine().pool.checkedout())
            return answer(call)

        return looked

    fake.answer = look(UNKNOWN)
    assert client.post(f"/api/v1/organisations/{target}/approve", headers=key()).status_code == 202
    fake.answer = look(fake.succeed)
    assert client.get("/api/v1/organisations").status_code == 200
    db.execute(update(BlockchainTransaction).values(created_at=func.now() - timedelta(minutes=6)))
    db.commit()
    monkeypatch.setattr(reconcile, "GatewayClient", fake.client)
    assert reconcile.main() == 0
    # The approval, the two organisations of the list, and the reconcile command.
    assert in_use == [0, 0, 0, 0]


def test_the_token_carries_every_claim_the_gateway_requires(world, ledger):
    batch = world.pending_batch()
    world.run(on_ledger(batch.data_hash))
    token = ledger.calls[0].token
    claims = jwt.decode(
        token,
        security.token_key().public_key(),
        algorithms=["ES256"],
        audience="medishield",
        issuer="medishield-api",
    )
    # The list in gateway/src/token.ts.
    assert set(claims) == {
        "iss", "aud", "sub", "org", "role", "admin", "csrf", "iat", "exp", "jti",
    }  # fmt: skip
    assert (claims["sub"], claims["org"], claims["role"], claims["admin"]) == (
        "service:reconcile", "ManufacturerMSP", "MANUFACTURER", False,
    )  # fmt: skip
    assert claims["exp"] - claims["iat"] == 60


def test_the_api_refuses_a_reconcile_token(client, world):
    token = security.create_service_token("RegulatorMSP", "REGULATOR")
    client.cookies.set("medishield_session", token)
    claims = jwt.decode(token, options={"verify_signature": False})
    client.headers["X-CSRF-Token"] = claims["csrf"]
    for method, url in [
        ("GET", "/api/v1/auth/me"),
        ("GET", "/api/v1/organisations"),
        ("POST", "/api/v1/auth/logout"),
    ]:
        response = client.request(method, url)
        assert (response.status_code, response.json()["code"]) == (401, "NOT_AUTHENTICATED")
