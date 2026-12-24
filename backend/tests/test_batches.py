import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import httpx
import jwt
import pytest
from conftest import browser, log_in, make_user, refusal
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core import security
from app.core.db import get_engine
from app.core.hashing import batch_hash
from app.models import AuditLog, BlockchainTransaction, Medicine, MedicineBatch
from app.services import ledger as service

MAKER = "clerk@manufacturer.medishield.example"
BATCHES = "/api/v1/batches"
NEW_KEY = "; to try again, use a new Idempotency-Key"


def make_medicine(db, manufacturer_id, code: str = "PCM-500") -> Medicine:
    medicine = Medicine(
        manufacturer_id=manufacturer_id,
        code=code,
        brand_name="Calmol",
        generic_name="Paracetamol",
        strength="500 mg",
        dosage_form="tablet",
    )
    db.add(medicine)
    db.commit()
    return medicine


def body(medicine_id, batch_no: str = "B-1") -> dict:
    return {
        "medicineId": str(medicine_id),
        "batchNo": batch_no,
        "manufactureDate": "2026-01-31",
        "expiryDate": "2028-01-31",
    }


def key(value: uuid.UUID | None = None) -> dict:
    return {"Idempotency-Key": str(value or uuid.uuid4())}


@pytest.fixture
def maker(client, db, ledger):
    user = make_user(db, MAKER)
    medicine = make_medicine(db, user.organisation_id)
    log_in(client, MAKER)
    client.medicine_id, client.user_id = medicine.id, user.id
    return client


@pytest.fixture
def live_maker(live):
    app, fake, db = live
    user = make_user(db, MAKER)
    medicine_id = make_medicine(db, user.organisation_id).id
    db.rollback()  # the test's own session must hold no connection
    client = browser(app)
    log_in(client, MAKER)
    return app, fake, db, client, body(medicine_id)


def register(client, headers=None, **changes):
    return client.post(BATCHES, json=body(client.medicine_id) | changes, headers=headers or key())


def rows(db):
    """The batches and the transaction rows, as they are stored now."""
    db.expire_all()
    return db.scalars(select(MedicineBatch)).all(), db.scalars(select(BlockchainTransaction)).all()


def test_a_committed_batch_returns_201_and_the_ledger_got_the_hash_of_the_row(maker, db, ledger):
    response = register(maker)
    assert response.status_code == 201
    (batch,), (row,) = rows(db)
    medicine = db.get(Medicine, batch.medicine_id)
    expected = batch_hash(batch, medicine, "ManufacturerMSP")
    assert batch.data_hash == expected
    assert response.json() == {
        "id": str(batch.id),
        "medicineId": str(medicine.id),
        "manufacturerMsp": "ManufacturerMSP",
        "medicineCode": "PCM-500",
        "brandName": "Calmol",
        "batchNo": "B-1",
        "manufactureDate": "2026-01-31",
        "expiryDate": "2028-01-31",
        "dataHash": expected,
        "status": "COMMITTED",
        "txId": "tx-1",
        "recallStatus": "NONE",
        "pending": False,
    }
    (call,) = ledger.calls
    assert (call.msp_id, call.operation) == ("ManufacturerMSP", "RegisterMedicineBatch")
    assert call.args == {"batchId": str(batch.id), "dataHash": expected, "expiryDate": "2028-01-31"}
    # A token made for the gateway. Nothing of the user's session goes there.
    session_token = maker.cookies["medishield_session"]
    assert session_token not in call.sent and maker.headers["X-CSRF-Token"] not in call.sent
    claims = jwt.decode(
        call.token,
        security.token_key().public_key(),
        algorithms=["ES256"],
        audience="medishield-gateway",
        issuer="medishield-api",
    )
    assert set(claims) == {"iss", "aud", "sub", "org", "role", "iat", "exp", "jti"}
    assert (claims["sub"], claims["org"], claims["role"]) == (
        str(maker.user_id), "ManufacturerMSP", "MANUFACTURER"
    )  # fmt: skip
    assert claims["exp"] - claims["iat"] == 120
    assert (row.status, row.tx_id, row.error_code) == ("COMMITTED", "tx-1", None)
    assert (row.function_name, row.entity_type, row.entity_id) == (
        "RegisterMedicineBatch", "medicine_batch", str(batch.id),
    )  # fmt: skip
    log = db.scalars(select(AuditLog)).one()
    assert (log.action, log.user_id, log.entity_id) == (
        "batch.register", maker.user_id, str(batch.id),
    )  # fmt: skip


def test_the_pending_row_is_saved_first_and_no_connection_is_held(live_maker, engine):
    app, fake, db, client, new = live_maker
    seen = {}

    def look(call):
        seen["connections_in_use"] = get_engine().pool.checkedout()
        # A session of its own sees only what is committed.
        with Session(engine) as other:
            batch, row = (
                other.scalars(select(MedicineBatch)).one(),
                other.scalars(select(BlockchainTransaction)).one(),
            )
            seen["row"] = (row.status, row.entity_id == str(batch.id))
        return fake.succeed(call)

    fake.answer = look
    assert client.post(BATCHES, json=new, headers=key()).status_code == 201
    assert seen == {"connections_in_use": 0, "row": ("PENDING", True)}


@pytest.mark.parametrize(
    "status, code",
    [
        (409, "ALREADY_EXISTS"),
        (409, "CONFLICT"),
        (409, "COMMIT_FAILED"),
        (403, "ORG_NOT_APPROVED"),
        (400, "INVALID_EXPIRY"),
    ],
)
def test_a_refusal_removes_the_batch_and_frees_its_number(maker, db, ledger, status, code):
    ledger.answer = refusal(status, code, txId="tx-refused")
    response = register(maker)
    assert response.status_code == status
    # A conflict may pass on a second try, which needs a new key.
    said = f"the contract says {code}" + (NEW_KEY if code == "CONFLICT" else "")
    assert response.json() == {"code": code, "message": said}
    batches, (row,) = rows(db)
    assert batches == []
    assert (row.status, row.error_code) == ("FAILED", code)
    # Only a transaction that Fabric rejected at commit has an ID worth keeping.
    assert row.tx_id == ("tx-refused" if code == "COMMIT_FAILED" else None)

    ledger.answer = ledger.succeed
    assert register(maker).status_code == 201
    batches, transactions = rows(db)
    assert len(batches) == 1 and len(transactions) == 2


def dropped(call):
    raise httpx.RemoteProtocolError("Server disconnected without sending a response.")


def timed_out(call):
    raise httpx.ReadTimeout("slow")


@pytest.mark.parametrize(
    "answer, tx_id",
    [
        (refusal(504, "COMMIT_UNKNOWN", txId="tx-lost"), "tx-lost"),
        (refusal(500, "INTERNAL"), None),
        (timed_out, None),
        (dropped, None),
    ],
)
def test_an_unknown_commit_returns_202_and_keeps_the_batch(maker, db, ledger, answer, tx_id):
    ledger.answer = answer
    response = register(maker)
    assert response.status_code == 202
    assert (response.json()["status"], response.json()["txId"]) == ("PENDING", tx_id)
    assert response.json()["pending"] is True
    assert maker.get(f"{BATCHES}/{response.json()['id']}").json() == response.json()
    (batch,), (row,) = rows(db)
    assert response.json()["id"] == str(batch.id)
    assert (row.status, row.tx_id, row.error_code) == ("PENDING", tx_id, None)
    assert len(ledger.calls) == 1


def stopped(call):
    raise httpx.ConnectError("refused")


@pytest.mark.parametrize("answer", [stopped, refusal(503, "LEDGER_UNAVAILABLE")])
def test_a_stopped_ledger_returns_503_and_leaves_nothing_pending(maker, db, ledger, answer):
    ledger.answer = answer
    response = register(maker)
    assert (response.status_code, response.json()["code"]) == (503, "LEDGER_UNAVAILABLE")
    assert response.json()["message"].endswith("nothing was written" + NEW_KEY)
    batches, (row,) = rows(db)
    assert batches == []
    assert (row.status, row.error_code) == ("FAILED", "LEDGER_UNAVAILABLE")


@pytest.mark.parametrize("status, code", [(401, "INVALID_TOKEN"), (403, "WRONG_ORGANISATION")])
def test_our_own_fault_is_a_502_without_details(maker, db, ledger, status, code):
    ledger.answer = refusal(status, code)
    response = register(maker)
    assert response.status_code == 502
    assert response.json() == {"code": "GATEWAY_ERROR", "message": "the ledger could not be used"}
    batches, (row,) = rows(db)
    assert batches == [] and (row.status, row.error_code) == ("FAILED", "GATEWAY_ERROR")


@pytest.mark.parametrize(
    "answer, status",
    [
        (None, 201),
        (refusal(504, "COMMIT_UNKNOWN", txId="tx-lost"), 202),
        (refusal(409, "ALREADY_EXISTS"), 409),
        (refusal(403, "ORG_NOT_APPROVED"), 403),
        (stopped, 503),
        (refusal(401, "INVALID_TOKEN"), 502),
    ],
)
def test_the_same_key_returns_the_first_result_and_calls_once(maker, db, ledger, answer, status):
    ledger.answer = answer or ledger.succeed
    headers = key()
    first = register(maker, headers)
    before = [len(each) for each in rows(db)]
    ledger.answer = ledger.succeed
    second = register(maker, headers)
    assert first.status_code == second.status_code == status
    if status < 300:
        assert second.json() == first.json()
    else:
        assert second.json()["code"] == first.json()["code"]
        # The failure is replayed for ever, so the repeat must say how to try again.
        assert second.json()["message"].endswith(NEW_KEY)
    assert len(ledger.calls) == 1
    assert [len(each) for each in rows(db)] == before


@pytest.mark.parametrize("change", [{"batchNo": "B-2"}, {"expiryDate": "2029-01-31"}])
def test_the_same_key_with_another_body_gives_409(maker, db, ledger, change):
    headers = key()
    register(maker, headers)
    response = register(maker, headers, **change)
    assert (response.status_code, response.json()["code"]) == (409, "IDEMPOTENCY_MISMATCH")
    assert len(ledger.calls) == 1
    assert [len(each) for each in rows(db)] == [1, 1]


def test_two_requests_together_call_the_gateway_once(live_maker, monkeypatch):
    app, fake, db, client, new = live_maker
    other = browser(app)
    log_in(other, MAKER)
    # Both look for the key before either has saved it, so the database must choose.
    both_looked = threading.Barrier(2, timeout=10)
    look_up, waited = service.by_key, threading.local()

    def look_up_together(session, own_key):
        found = look_up(session, own_key)
        if not getattr(waited, "done", False):
            waited.done = True
            both_looked.wait()
        return found

    monkeypatch.setattr(service, "by_key", look_up_together)
    headers = key()
    with ThreadPoolExecutor(2) as pool:
        answers = list(
            pool.map(lambda c: c.post(BATCHES, json=new, headers=headers), [client, other])
        )
    assert len(fake.calls) == 1
    # The loser finds the winner's row, still PENDING or already COMMITTED.
    assert sorted(a.status_code for a in answers) in ([201, 201], [201, 202])
    assert answers[0].json()["id"] == answers[1].json()["id"]
    assert [len(each) for each in rows(db)] == [1, 1]


def test_a_repeat_while_the_first_is_waiting_gets_202(live_maker):
    app, fake, db, client, new = live_maker
    headers, seen = key(), {}

    def repeat_meanwhile(call):
        other = browser(app)
        log_in(other, MAKER)
        seen["repeat"] = other.post(BATCHES, json=new, headers=headers)
        return fake.succeed(call)

    fake.answer = repeat_meanwhile
    first = client.post(BATCHES, json=new, headers=headers)
    assert (first.status_code, seen["repeat"].status_code) == (201, 202)
    assert seen["repeat"].json()["id"] == first.json()["id"]
    assert len(fake.calls) == 1


@pytest.mark.parametrize("answer", [None, refusal(409, "ALREADY_EXISTS")])
def test_a_row_that_is_already_settled_is_not_overwritten(live_maker, engine, answer):
    app, fake, db, client, new = live_maker

    def settled_by_someone_else(call):
        with Session(engine) as other:
            other.execute(update(BlockchainTransaction).values(status="COMMITTED"))
            other.commit()
        return (answer or fake.succeed)(call)

    fake.answer = settled_by_someone_else
    response = client.post(BATCHES, json=new, headers=key())
    (batch,), (row,) = rows(db)
    assert (row.status, row.error_code) == ("COMMITTED", None)
    assert (response.status_code, response.json()["id"]) == (201, str(batch.id))


@pytest.mark.parametrize(
    "answer, status",
    [(None, 202), (refusal(504, "COMMIT_UNKNOWN"), 202), (refusal(409, "ALREADY_EXISTS"), 409)],
)
def test_when_the_outcome_cannot_be_recorded(maker, db, ledger, monkeypatch, answer, status):
    def broken(*args, **kwargs):
        raise OperationalError("UPDATE", {}, Exception("gone"))

    monkeypatch.setattr(service, "settle", broken)
    ledger.answer = answer or ledger.succeed
    response = register(maker)
    # A committed batch is never reported as failed. A refusal still is: nothing was written.
    assert response.status_code == status
    (batch,), (row,) = rows(db)
    assert row.status == "PENDING"
    if status == 202:
        assert (response.json()["status"], response.json()["id"]) == ("PENDING", str(batch.id))


@pytest.mark.parametrize("headers", [{}, {"Idempotency-Key": "not-a-uuid"}])
def test_a_missing_key_gives_400(maker, db, ledger, headers):
    response = maker.post(BATCHES, json=body(maker.medicine_id), headers=headers)
    assert (response.status_code, response.json()["code"]) == (400, "INVALID_INPUT")
    assert ledger.calls == [] and rows(db) == ([], [])


@pytest.mark.parametrize(
    "change",
    [
        {"expiryDate": "2026-01-31"},
        {"expiryDate": "2025-01-01"},
        {"expiryDate": 1900000000},
        {"expiryDate": "1900022400"},
        {"expiryDate": "20280131  "},
        {"manufactureDate": "31/01/2026"},
        {"batchNo": " "},
        {"batchNo": "x" * 65},
        {"manufacturerMsp": "PharmacyMSP"},
    ],
)
def test_a_batch_that_is_not_valid_is_refused(maker, db, ledger, change):
    response = register(maker, **change)
    assert (response.status_code, response.json()["code"]) == (400, "INVALID_INPUT")
    assert ledger.calls == [] and rows(db) == ([], [])


def test_the_same_batch_number_twice_gives_409(maker, db, ledger):
    register(maker)
    response = register(maker)
    assert (response.status_code, response.json()["code"]) == (409, "ALREADY_USED")
    assert len(ledger.calls) == 1
    assert [len(each) for each in rows(db)] == [1, 1]


@pytest.fixture
def rival(app, db):
    """A second manufacturer with a medicine of its own."""
    user = make_user(db, "clerk@rival.medishield.example", "RivalMSP", "MANUFACTURER")
    medicine_id = make_medicine(db, user.organisation_id, "RIVAL").id
    client = browser(app)
    log_in(client, user.email)
    client.medicine_id = medicine_id
    return client


@pytest.mark.parametrize("medicine", ["rival", "unknown"])
def test_another_manufacturers_medicine_cannot_be_used(maker, rival, db, ledger, medicine):
    medicine_id = rival.medicine_id if medicine == "rival" else uuid.uuid4()
    response = register(maker, medicineId=str(medicine_id))
    assert (response.status_code, response.json()["code"]) == (404, "NOT_FOUND")
    assert ledger.calls == [] and rows(db) == ([], [])


def test_a_manufacturer_sees_only_its_own_batches(maker, rival, db):
    batch_id = register(maker).json()["id"]
    assert maker.get(f"{BATCHES}/{batch_id}").json()["status"] == "COMMITTED"
    assert [each["id"] for each in maker.get(BATCHES).json()] == [batch_id]
    assert rival.get(BATCHES).json() == []
    response = rival.get(f"{BATCHES}/{batch_id}")
    assert (response.status_code, response.json()["code"]) == (404, "NOT_FOUND")
    assert maker.get(f"{BATCHES}/{uuid.uuid4()}").status_code == 404


def test_the_batch_list_shows_the_ledger_state_and_comes_in_pages(maker, db, ledger):
    first = register(maker, batchNo="A").json()
    ledger.answer = refusal(504, "COMMIT_UNKNOWN", txId="tx-lost")
    second = register(maker, batchNo="B").json()
    assert maker.get(BATCHES).json() == [first, second]
    assert maker.get(f"{BATCHES}?limit=1&offset=1").json() == [second]
    assert maker.get(f"{BATCHES}?limit=101").status_code == 400


@pytest.fixture
def regulator(app, db):
    make_user(db, "clerk@regulator.medishield.example", "RegulatorMSP", "REGULATOR")
    client = browser(app)
    log_in(client, "clerk@regulator.medishield.example")
    return client


def test_the_regulator_reads_every_manufacturers_batches(maker, rival, regulator, db):
    own = register(maker, batchNo="A").json()
    theirs = body(rival.medicine_id, "B")
    # The rival has no gateway, so its batch is made by hand.
    batch = MedicineBatch(
        medicine_id=rival.medicine_id,
        batch_no=theirs["batchNo"],
        manufacture_date=date(2026, 1, 31),
        expiry_date=date(2028, 1, 31),
        data_hash="0" * 64,
    )
    db.add(batch)
    db.flush()
    db.add(
        BlockchainTransaction(
            function_name="RegisterMedicineBatch",
            entity_type="medicine_batch",
            entity_id=str(batch.id),
            idempotency_key=uuid.uuid4(),
            request_hash="0" * 64,
            status="COMMITTED",
        )
    )
    db.commit()
    listed = regulator.get(BATCHES).json()
    assert [
        (each["batchNo"], each["manufacturerMsp"], each["medicineCode"]) for each in listed
    ] == [
        ("A", "ManufacturerMSP", "PCM-500"),
        ("B", "RivalMSP", "RIVAL"),
    ]
    assert listed[0] == own
    assert regulator.get(f"{BATCHES}/{own['id']}").json() == own
    assert regulator.get(f"{BATCHES}/{batch.id}").json() == listed[1]
    assert regulator.get(f"{BATCHES}/{uuid.uuid4()}").status_code == 404


def test_the_regulator_makes_neither_batches_nor_units(maker, regulator, db, ledger):
    batch_id = register(maker).json()["id"]
    attempts = [
        regulator.post(BATCHES, json=body(maker.medicine_id, "B-2"), headers=key()),
        regulator.post(f"{BATCHES}/{batch_id}/units", json={"count": 1}, headers=key()),
    ]
    assert [(a.status_code, a.json()["code"]) for a in attempts] == [(403, "FORBIDDEN")] * 2
    assert len(ledger.calls) == 1 and [len(each) for each in rows(db)] == [1, 1]


@pytest.mark.parametrize(
    "search, found",
    [
        ("_", ["AB_1"]),
        ("%", ["AB%2"]),
        ("/", ["AB/3"]),
        ("ab", ["AB%2", "AB-4", "AB/3", "AB_1"]),
        ("B-4", ["AB-4"]),
        ("none", []),
    ],
)
def test_batch_no_matches_a_part_in_any_case(maker, regulator, search, found):
    for batch_no in ["AB_1", "AB%2", "AB/3", "AB-4"]:
        register(maker, batchNo=batch_no)
    for client in [maker, regulator]:
        response = client.get(BATCHES, params={"batchNo": search})
        assert response.status_code == 200
        assert sorted(each["batchNo"] for each in response.json()) == found


def test_batch_no_finds_no_other_manufacturers_batch(maker, rival):
    register(maker)
    assert rival.get(BATCHES, params={"batchNo": "B"}).json() == []


def test_a_batch_no_that_no_batch_can_have_is_refused(maker):
    # PostgreSQL cannot take a zero byte, and it must not count as our fault.
    response = maker.get(BATCHES, params={"batchNo": "B\x00"})
    assert (response.status_code, response.json()["code"]) == (400, "INVALID_INPUT")


def test_a_batch_is_pending_while_a_recall_request_is_not_settled(maker, db, ledger):
    batch_id = register(maker).json()["id"]
    ledger.answer = refusal(504, "COMMIT_UNKNOWN")
    asked = maker.post(
        "/api/v1/recalls", json={"batchId": batch_id, "reason": "glass"}, headers=key()
    )
    assert asked.status_code == 202
    batch = maker.get(f"{BATCHES}/{batch_id}").json()
    # "status" is still that of the registration.
    assert (batch["status"], batch["pending"]) == ("COMMITTED", True)
    row = db.scalars(
        select(BlockchainTransaction).where(BlockchainTransaction.status == "PENDING")
    ).one()
    assert service.settle(db, row.id, row.function_name, "COMMITTED")
    batch = maker.get(f"{BATCHES}/{batch_id}").json()
    assert (batch["recallStatus"], batch["pending"]) == ("REQUESTED", False)


@pytest.mark.parametrize(
    "msp_id, role",
    [
        ("DistributorMSP", "DISTRIBUTOR"),
        ("PharmacyMSP", "PHARMACY"),
    ],
)
def test_distributors_and_pharmacies_use_no_batches(maker, app, db, ledger, msp_id, role):
    make_user(db, "other@medishield.example", msp_id, role)
    other = browser(app)
    log_in(other, "other@medishield.example")
    attempts = [
        other.post(BATCHES, json=body(maker.medicine_id), headers=key()),
        other.get(BATCHES),
        other.get(f"{BATCHES}/{uuid.uuid4()}"),
    ]
    assert [a.status_code for a in attempts] == [403, 403, 403]
    assert ledger.calls == [] and db.scalar(select(func.count(MedicineBatch.id))) == 0


def test_a_batch_without_a_gateway_leaves_nothing_pending(rival, db, ledger):
    response = register(rival)
    assert (response.status_code, response.json()["code"]) == (502, "GATEWAY_ERROR")
    batches, (row,) = rows(db)
    assert batches == [] and row.status == "FAILED"
    assert ledger.calls == []


CHECK = {
    "code": "OPERATOR_CHECK_NEEDED",
    "message": "the ledger holds this transaction but our record says it failed; "
    "an operator must check",
}


@pytest.fixture
def failed_meanwhile(live_maker, engine):
    """The row is marked FAILED while Fabric is committing. Returns a function that registers."""
    app, fake, db, client, new = live_maker

    def failed_by_someone_else(call):
        with Session(engine) as other:
            other.execute(
                update(BlockchainTransaction).values(status="FAILED", error_code="NOT_ON_LEDGER")
            )
            other.commit()
        return fake.succeed(call)

    fake.answer = failed_by_someone_else
    headers = key()
    return lambda: client.post(BATCHES, json=new, headers=headers), fake, db


def test_a_commit_that_finds_its_row_failed_is_not_reported_as_nothing_written(
    failed_meanwhile, caplog
):
    post, fake, db = failed_meanwhile
    first = post()
    assert (first.status_code, first.json()) == (500, CHECK)
    (record,) = [each for each in caplog.records if each.levelname == "ERROR"]
    assert "tx-1" in record.getMessage()
    # And so is every repeat of the key.
    again = post()
    assert (again.status_code, again.json()) == (500, CHECK)
    assert len(fake.calls) == 1
    _, (row,) = rows(db)
    assert (row.status, row.error_code, row.tx_id) == ("FAILED", "OPERATOR_CHECK_NEEDED", "tx-1")


def test_the_warning_is_given_even_if_it_cannot_be_recorded(failed_meanwhile, monkeypatch, caplog):
    post, fake, db = failed_meanwhile

    def broken(*args, **kwargs):
        raise OperationalError("UPDATE", {}, Exception("gone"))

    monkeypatch.setattr(service, "mark_for_operator", broken)
    response = post()
    assert (response.status_code, response.json()) == (500, CHECK)
    assert "OperationalError" in caplog.text
    _, (row,) = rows(db)
    assert (row.status, row.error_code) == ("FAILED", "NOT_ON_LEDGER")


def test_a_repeat_whose_batch_has_just_been_removed_gets_the_failure(
    maker, db, ledger, monkeypatch
):
    ledger.answer = refusal(504, "COMMIT_UNKNOWN")
    headers = key()
    register(maker, headers)
    submit = service.submit

    def reconciled_just_after(*args, **kwargs):
        outcome = submit(*args, **kwargs)
        row = db.scalars(select(BlockchainTransaction)).one()
        service.settle(db, row.id, row.function_name, "FAILED", error_code="NOT_ON_LEDGER")
        return outcome

    monkeypatch.setattr(service, "submit", reconciled_just_after)
    response = register(maker, headers)
    assert (response.status_code, response.json()["code"]) == (409, "NOT_ON_LEDGER")


def test_a_batch_that_cannot_be_removed_leaves_its_row_pending(maker, db, ledger):
    # A real failure of the deletion inside settle. The test's rollback removes the trigger.
    db.execute(
        text(
            "CREATE FUNCTION refuse_delete() RETURNS trigger LANGUAGE plpgsql AS"
            " $$ BEGIN RAISE EXCEPTION 'no deletion'; END $$"
        )
    )
    db.execute(
        text(
            "CREATE TRIGGER refuse_delete BEFORE DELETE ON medicine_batches"
            " FOR EACH ROW EXECUTE FUNCTION refuse_delete()"
        )
    )
    db.commit()
    ledger.answer = refusal(409, "ALREADY_EXISTS")
    assert register(maker).status_code == 409
    (batch,), (row,) = rows(db)
    assert (row.status, row.error_code, row.entity_id) == ("PENDING", None, str(batch.id))


def test_only_a_batch_registration_removes_its_batch(maker, db):
    batch_id = register(maker).json()["id"]
    # Another function's failure, with the same ID.
    row = BlockchainTransaction(
        function_name="SuspendOrganisation",
        entity_type="medicine_batch",
        entity_id=batch_id,
        idempotency_key=uuid.uuid4(),
        request_hash="0" * 64,
        status="PENDING",
    )
    db.add(row)
    db.commit()
    assert service.settle(db, row.id, row.function_name, "FAILED", error_code="X")
    assert db.scalar(select(func.count(MedicineBatch.id))) == 1
