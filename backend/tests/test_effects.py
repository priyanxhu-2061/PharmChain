"""What a settled write changes, and the lock on rows whose change is not settled."""

import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import jwt
import pytest
from conftest import browser, log_in, make_user, refusal
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from test_batches import BATCHES, MAKER, body, key, make_medicine
from test_reconcile import add_sold_unit, on_ledger, redeem

from app import reconcile
from app.core.errors import ApiError
from app.models import (
    AuditLog,
    Base,
    BlockchainTransaction,
    MedicineBatch,
    MedicineUnit,
    Organisation,
    Redemption,
    ScanRecord,
)
from app.services import ledger as service
from app.services.effects import EFFECTS, REGISTER_BATCH, Effect
from app.services.users import CurrentUser, service_actor

LOST = refusal(504, "COMMIT_UNKNOWN", txId="tx-lost")


@pytest.fixture
def system(live):
    """A signed-in manufacturer, on sessions and connections that are really separate."""
    app, fake, db = live
    user = make_user(db, MAKER)
    medicine_id = make_medicine(db, user.organisation_id).id
    # The ledger is looked at by the regulator too.
    make_user(db, "clerk@regulator.medishield.example", "RegulatorMSP", "REGULATOR")
    signed_in = browser(app)
    log_in(signed_in, MAKER)

    class System:
        ledger, session, client = fake, db, signed_in
        actor = CurrentUser(
            id=user.id,
            organisation_id=user.organisation_id,
            email=MAKER,
            msp_id="ManufacturerMSP",
            role="MANUFACTURER",
            is_admin=False,
            csrf="",
        )

        def register(self, headers=None, batch_no="B-1"):
            return signed_in.post(
                BATCHES, json=body(medicine_id, batch_no), headers=headers or key()
            )

        def packs(self) -> list[uuid.UUID]:
            """Two sold packs, PACK1 and PACK2."""
            return [add_sold_unit(db, medicine_id, user, code) for code in ("PACK1", "PACK2")]

        def pack(self, unit_id) -> tuple[str, bool]:
            """Its status here, and whether it is locked."""
            db.rollback()
            db.expire_all()
            unit = db.get(MedicineUnit, unit_id)
            return unit.status_cache, unit.pending_tx_id is not None

        def redemptions(self) -> dict:
            db.rollback()
            return dict(db.execute(select(Redemption.id, Redemption.unit_id)).all())

        def batches(self, count: int) -> list[uuid.UUID]:
            """Committed batches, in ID order. The last ID is stored first."""
            ids = sorted(uuid.uuid4() for _ in range(count))
            for number, batch_id in reversed(list(enumerate(ids))):
                db.add(
                    MedicineBatch(
                        id=batch_id,
                        medicine_id=medicine_id,
                        batch_no=f"N-{number}",
                        manufacture_date=date(2026, 1, 1),
                        expiry_date=date(2028, 1, 1),
                        data_hash="0" * 64,
                    )
                )
                db.flush()
            db.commit()
            return ids

        def pending(self) -> uuid.UUID:
            """The row of a write whose outcome is not known."""
            row = BlockchainTransaction(
                function_name="SuspendOrganisation",
                entity_type="organisation",
                entity_id=str(uuid.uuid4()),
                idempotency_key=uuid.uuid4(),
                request_hash="0" * 64,
                status="PENDING",
            )
            db.add(row)
            db.commit()
            return row.id

        def locks(self) -> dict:
            db.rollback()
            return dict(db.execute(select(MedicineBatch.id, MedicineBatch.pending_tx_id)).all())

        def rows(self) -> list[BlockchainTransaction]:
            db.rollback()
            db.expire_all()
            return db.scalars(select(BlockchainTransaction)).all()

        def submit(self, ids, headers_key=None, **changes):
            """A write that changes these batches, in a session of its own, as a request does."""
            arguments = {
                "key": headers_key or uuid.uuid4(),
                "operation": "SuspendOrganisation",
                "request": {"ids": [str(each) for each in ids]},
                "entity_type": "organisation",
                "entity_id": str(uuid.uuid4()),
                "action": "test",
            }

            def prepare(row_id):
                service.take(session, MedicineBatch, ids, row_id)
                return {}

            with Session(db.get_bind()) as session:
                return service.submit(
                    session, fake.client(), self.actor, prepare=prepare, **arguments | changes
                )

        def age(self) -> None:
            """Old enough for reconcile."""
            db.rollback()
            db.execute(
                update(BlockchainTransaction).values(created_at=func.now() - timedelta(minutes=6))
            )
            db.commit()

        def reconcile(self) -> int:
            with Session(db.get_bind()) as session:
                return reconcile.reconcile(session, fake.client())

        def on_ledger(self):
            """The answer of gateways whose ledger holds the one batch."""
            db.rollback()
            return on_ledger(db.scalar(select(MedicineBatch.data_hash)))

    return System()


def wait_for_blocked(session: Session, count: int = 1) -> None:
    """Until that many sessions of this database wait for a lock."""
    query = text(
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    for _ in range(500):
        waiting = session.scalar(query)
        session.rollback()  # the view is frozen inside one transaction
        if waiting >= count:
            return
        time.sleep(0.01)
    pytest.fail("no session waits for a lock")


@pytest.fixture
def counted(monkeypatch):
    """Records each effect of a batch registration that runs."""
    ran = []

    def record(name, effect):
        def run(session, row):
            ran.append((name, row.entity_id, row.status))
            effect(session, row)

        return run

    real = EFFECTS[REGISTER_BATCH]
    monkeypatch.setitem(
        EFFECTS,
        REGISTER_BATCH,
        Effect(record("committed", real.on_committed), record("failed", real.on_failed)),
    )
    return ran


# --- Effects ---


def test_every_function_that_can_be_submitted_can_be_reconciled():
    assert set(EFFECTS) == set(reconcile.PROOFS) | set(reconcile.EXPECTED)
    assert not set(reconcile.PROOFS) & set(reconcile.EXPECTED)


@pytest.mark.parametrize(
    "answer, status, expected",
    [(None, 201, "committed"), (refusal(409, "ALREADY_EXISTS"), 409, "failed")],
)
def test_the_request_runs_the_effect_once(system, counted, answer, status, expected):
    system.ledger.answer = answer or system.ledger.succeed
    headers = key()
    assert system.register(headers).status_code == status
    assert system.register(headers).status_code == status  # a repeat runs nothing
    (row,) = system.rows()
    assert counted == [(expected, row.entity_id, expected.upper())]


@pytest.mark.parametrize("found, expected", [(True, "committed"), (False, "failed")])
def test_reconcile_runs_the_effect_once(system, counted, found, expected):
    system.ledger.answer = LOST
    assert system.register().status_code == 202
    assert counted == []  # nothing is settled yet
    ((batch_id, lock),) = system.locks().items()
    (row,) = system.rows()
    assert lock == row.id
    system.age()
    system.ledger.answer = system.on_ledger() if found else refusal(404, "NOT_FOUND")
    assert system.reconcile() == system.reconcile() == 0
    assert counted == [(expected, str(batch_id), expected.upper())]
    assert system.locks() == ({batch_id: None} if found else {})


@pytest.mark.parametrize("first", ["request", "reconcile"])
def test_the_request_and_reconcile_together_run_the_effect_once(
    system, counted, monkeypatch, capsys, first
):
    """Both try to settle one row: the first is inside its effect while the second waits for it."""
    real, entered = EFFECTS[REGISTER_BATCH], threading.Event()

    def slow(session, row):
        entered.set()
        with Session(system.session.get_bind()) as watcher:
            wait_for_blocked(watcher)
        real.on_committed(session, row)

    monkeypatch.setitem(EFFECTS, REGISTER_BATCH, Effect(slow, real.on_failed))
    reconciling, sent = [], {}

    def answer(call):
        if call.operation == "GetBatch":
            return on_ledger(sent["dataHash"])(call)
        # The row is saved, and the request has yet to settle it.
        sent.update(call.args)
        system.age()
        if first == "reconcile":
            reconciling.append(pool.submit(system.reconcile))
            assert entered.wait(10)
        return system.ledger.succeed(call)

    system.ledger.answer = answer
    with ThreadPoolExecutor(2) as pool:
        request = pool.submit(system.register)
        if first == "request":
            assert entered.wait(10)
            reconciling.append(pool.submit(system.reconcile))
        response = request.result(20)
        assert reconciling[0].result(20) == 0
    assert (response.status_code, response.json()["status"]) == (201, "COMMITTED")
    assert ("already settled" in capsys.readouterr().out) == (first == "request")
    assert [name for name, *_ in counted] == ["committed"]
    (row,) = system.rows()
    assert (row.status, list(system.locks().values())) == ("COMMITTED", [None])


@pytest.mark.parametrize("by", ["request", "reconcile"])
@pytest.mark.parametrize("found, status", [(True, 202), (False, 409)])
@pytest.mark.parametrize(
    "fault", [RuntimeError("a bug"), ApiError(409, "CHANGE_PENDING", "a bug")], ids=["bug", "api"]
)
def test_an_exception_in_an_effect_changes_nothing(
    system, monkeypatch, caplog, by, found, status, fault
):
    real = EFFECTS[REGISTER_BATCH]

    def broken(session, row):
        # After a change of its own, which must go too.
        session.execute(update(MedicineBatch).values(batch_no="changed"))
        raise fault

    system.ledger.answer = LOST
    if by == "reconcile":
        assert system.register().status_code == 202
    monkeypatch.setitem(EFFECTS, REGISTER_BATCH, Effect(broken, broken))
    if by == "request":
        system.ledger.answer = system.ledger.succeed if found else refusal(409, "ALREADY_EXISTS")
        # Never "failed" after a commit on Fabric.
        response = system.register()
        assert response.status_code == status
        assert found or response.json()["code"] == "ALREADY_EXISTS"
        # Where it happened, and never the message.
        (record,) = [each for each in caplog.records if each.levelname == "ERROR"]
        said = record.getMessage()
        assert REGISTER_BATCH in said and type(fault).__name__ in said and "a bug" not in said
        assert re.search(r"test_effects\.py:\d+", said)
    system.age()
    system.ledger.answer = system.on_ledger() if found else refusal(404, "NOT_FOUND")
    if by == "reconcile":
        assert system.reconcile() == 1

    (row,) = system.rows()
    assert (row.status, row.error_code) == ("PENDING", None)
    batch = system.session.scalars(select(MedicineBatch)).one()
    assert (batch.batch_no, batch.pending_tx_id) == ("B-1", row.id)
    # Once the bug is gone, reconcile settles it.
    monkeypatch.setitem(EFFECTS, REGISTER_BATCH, real)
    assert system.reconcile() == 0
    assert list(system.locks().values()) == ([None] if found else [])


def test_a_fault_while_logging_does_not_hide_a_commit(system, monkeypatch, caplog):
    def broken(*args, **kwargs):
        raise RuntimeError("a bug")

    monkeypatch.setattr(service, "settle", broken)
    monkeypatch.setattr(service, "place_of", broken)
    response = system.register()
    assert (response.status_code, response.json()["status"]) == (202, "PENDING")
    assert "not recorded: RuntimeError" in caplog.text


def test_a_function_without_an_effect_is_neither_stored_nor_sent(system):
    prepared = []
    with Session(system.session.get_bind()) as session, pytest.raises(LookupError):
        service.submit(
            session, system.ledger.client(), system.actor, key=uuid.uuid4(), operation="Unknown",
            request={}, entity_type="x", entity_id="x", action="x", prepare=prepared.append,
        )  # fmt: skip
    assert prepared == [] and system.ledger.calls == [] and system.rows() == []


def test_a_function_without_an_effect_is_not_settled(system):
    row_id = system.pending()
    with Session(system.session.get_bind()) as session, pytest.raises(KeyError):
        service.settle(session, row_id, "Unknown", "COMMITTED")
    (row,) = system.rows()
    assert (row.id, row.status) == (row_id, "PENDING")


# --- The one use of a scratch code ---


@pytest.mark.parametrize(
    "answer, status, pack, kept",
    [
        (None, "COMMITTED", ("REDEEMED", False), True),
        (refusal(409, "RECALLED"), "FAILED", ("SOLD", False), False),
        (LOST, "PENDING", ("SOLD", True), True),
    ],
)
def test_a_redemption_follows_its_outcome(system, answer, status, pack, kept):
    unit_id, other_id = system.packs()
    engine, gateway = system.session.get_bind(), system.ledger.client()
    # Another pack's redemption is never touched.
    with Session(engine) as session:
        redeem(session, gateway, other_id, "PACK2")
    (other,) = system.redemptions()
    system.ledger.answer = answer or system.ledger.succeed
    with Session(engine) as session:
        if status == "FAILED":
            with pytest.raises(ApiError):
                redeem(session, gateway, unit_id)
        else:
            assert redeem(session, gateway, unit_id).status == status
    (row,) = [each for each in system.rows() if each.entity_id == "PACK1"]
    assert row.status == status
    assert system.pack(unit_id) == pack and system.pack(other_id) == ("REDEEMED", False)
    assert system.redemptions() == {other: other_id} | ({row.id: unit_id} if kept else {})


def test_a_write_that_no_user_asked_for_names_the_service(system):
    unit_id, _ = system.packs()
    with Session(system.session.get_bind()) as session:
        actor = service_actor(session)
        redeem(session, system.ledger.client(), unit_id)
    regulator = system.session.scalar(
        select(Organisation.id).where(Organisation.msp_id == "RegulatorMSP")
    )
    assert (actor.id, actor.organisation_id, actor.is_admin) == (None, regulator, False)
    (call,) = system.ledger.calls
    claims = jwt.decode(call.token, options={"verify_signature": False})
    assert (call.msp_id, claims["org"], claims["role"], claims["sub"]) == (
        "RegulatorMSP", "RegulatorMSP", "REGULATOR", "service:verify",
    )  # fmt: skip
    entry = system.session.scalars(select(AuditLog).where(AuditLog.action == "unit.redeem")).one()
    assert (entry.user_id, entry.entity_type, entry.entity_id) == (None, "medicine_unit", "PACK1")


def scanned_then_refused(engine, fake):
    """An "answer" that refuses units whose first label was scanned before the outcome."""

    def answer(call):
        if call.operation != "RegisterMedicineUnits":
            return fake.succeed(call)
        with Session(engine) as session:
            unit = session.scalars(
                select(MedicineUnit).where(
                    MedicineUnit.unit_code == call.args["unitsJson"][0]["unitId"]
                )
            ).one()
            session.add(
                ScanRecord(
                    unit_id=unit.id, submitted_code=unit.unit_code, stage="SCAN",
                    code_result="NONE", result="NOT_REGISTERED", reference="WXYZ6789",
                )
            )  # fmt: skip
            session.commit()
        return refusal(409, "RECALLED")(call)

    return answer


def test_a_scan_does_not_keep_units_that_the_ledger_refused(system):
    """Their labels may have been scanned before the outcome was known."""
    (batch_id,) = system.batches(1)
    row = BlockchainTransaction(
        function_name="RegisterMedicineBatch", entity_type="medicine_batch",
        entity_id=str(batch_id), idempotency_key=uuid.uuid4(), request_hash="0" * 64,
        status="COMMITTED",
    )  # fmt: skip
    system.session.add(row)
    system.session.commit()

    system.ledger.answer = scanned_then_refused(system.session.get_bind(), system.ledger)
    response = system.client.post(f"{BATCHES}/{batch_id}/units", json={"count": 1}, headers=key())
    assert (response.status_code, response.json()["code"]) == (409, "RECALLED")
    system.session.rollback()
    assert system.session.scalars(select(MedicineUnit)).all() == []
    scan = system.session.scalars(select(ScanRecord)).one()
    assert scan.unit_id is None and scan.submitted_code


# --- The lock ---


def test_every_table_with_the_column_is_released():
    with_column = {t.name for t in Base.metadata.sorted_tables if "pending_tx_id" in t.c}
    assert {each.__tablename__ for each in service.LOCKED} == with_column


@pytest.mark.parametrize(
    "answer, released",
    [(None, True), (refusal(409, "INVALID_STATE"), True), (LOST, False)],
)
def test_rows_are_locked_until_the_change_is_settled(system, answer, released):
    ids, other = system.batches(3), system.pending()
    service.take(system.session, MedicineBatch, ids[2:], other)
    system.session.commit()
    seen = {}

    def look(call):
        seen.update(system.locks())
        return (answer or system.ledger.succeed)(call)

    system.ledger.answer = look
    if answer in (None, LOST):
        system.submit(ids[:2])
    else:
        with pytest.raises(ApiError):
            system.submit(ids[:2])
    mine = next(row.id for row in system.rows() if row.id != other)
    assert seen == {ids[0]: mine, ids[1]: mine, ids[2]: other}
    # Another change's lock stays.
    left = None if released else mine
    assert system.locks() == {ids[0]: left, ids[1]: left, ids[2]: other}


def test_a_refused_take_records_nothing_and_its_key_stays_free(system):
    ids, same_key = system.batches(2), uuid.uuid4()
    other = system.pending()
    service.take(system.session, MedicineBatch, ids[1:], other)
    system.session.commit()
    with pytest.raises(ApiError) as refused:
        system.submit(ids, same_key)
    assert (refused.value.status, refused.value.code) == (409, "CHANGE_PENDING")
    assert [row.id for row in system.rows()] == [other] and system.ledger.calls == []
    assert (
        system.session.scalar(select(func.count(AuditLog.id)).where(AuditLog.action == "test")) == 0
    )
    assert system.locks() == {ids[0]: None, ids[1]: other}

    service.settle(system.session, other, "SuspendOrganisation", "COMMITTED")
    outcome = system.submit(ids, same_key)
    assert (outcome.status, outcome.replayed) == ("COMMITTED", False)


def test_a_row_that_does_not_exist_is_not_taken(system):
    (batch_id,) = system.batches(1)
    row_id = system.pending()
    with pytest.raises(ApiError) as refused:
        service.take(system.session, MedicineBatch, [batch_id, uuid.uuid4()], row_id)
    assert refused.value.code == "CHANGE_PENDING"


def test_overlapping_changes_at_once_give_one_success(system):
    ids = system.batches(6)
    ways = [ids[:4], list(reversed(ids[2:]))]
    for _ in range(15):
        start = threading.Barrier(2, timeout=10)
        system.ledger.answer = LOST  # so that the winner keeps its lock

        def change(chosen, start=start):
            start.wait()
            try:
                return system.submit(chosen).status
            except ApiError as error:
                return error.code

        before = len(system.rows())
        with ThreadPoolExecutor(2) as pool:
            said = list(pool.map(change, ways))
        assert sorted(said) == ["CHANGE_PENDING", "PENDING"]
        winner = ways[said.index("PENDING")]
        assert {each for each, lock in system.locks().items() if lock} == set(winner)
        assert len(system.rows()) == before + 1
        for row in system.rows():
            if row.status == "PENDING":
                service.settle(system.session, row.id, row.function_name, "COMMITTED")


@pytest.mark.parametrize("step", ["take", "settle"])
def test_locks_are_taken_in_id_order(system, step):
    """While the lowest row is held by someone else, no higher one is locked. So two changes
    that share rows can never wait for each other."""
    ids, row_id = system.batches(3), system.pending()
    engine = system.session.get_bind()
    if step == "settle":
        service.take(system.session, MedicineBatch, ids, row_id)
        system.session.commit()

    def work():
        with Session(engine) as session:
            if step == "take":
                service.take(session, MedicineBatch, list(reversed(ids)), row_id)
                session.commit()
            else:
                service.settle(session, row_id, "SuspendOrganisation", "COMMITTED")

    lock = select(MedicineBatch.id).with_for_update(nowait=True)
    with ThreadPoolExecutor(1) as pool:
        with Session(engine) as holder:
            holder.execute(lock.where(MedicineBatch.id == ids[0]))
            working = pool.submit(work)
            wait_for_blocked(system.session)
            holder.execute(lock.where(MedicineBatch.id.in_(ids[1:])))  # raises if one is locked
        working.result(10)
    assert set(system.locks().values()) == ({row_id} if step == "take" else {None})


# --- Keys ---


def test_replayed_tells_a_stored_answer_from_a_new_one(system):
    ids, same_key = system.batches(1), uuid.uuid4()
    first, again = (system.submit(ids, same_key, entity_id="same") for _ in range(2))
    assert (first.replayed, again.replayed) == (False, True)
    assert (again.entity_id, again.status, again.tx_id) == ("same", first.status, first.tx_id)
    assert len(system.ledger.calls) == 1


def test_a_request_that_reconcile_settled_first_is_not_a_replay(system):
    """Its own rows were saved, so what it made is still the answer."""

    def settled_first(call):
        with Session(system.session.get_bind()) as other:
            row_id = other.scalar(select(BlockchainTransaction.id))
            service.settle(other, row_id, "SuspendOrganisation", "COMMITTED")
        return LOST(call)

    system.ledger.answer = settled_first
    outcome = system.submit(system.batches(1))
    assert (outcome.status, outcome.replayed) == ("COMMITTED", False)


def test_known_answers_a_stored_key_and_sends_nothing(system):
    ids, same_key = system.batches(1), uuid.uuid4()
    request = {"ids": [str(ids[0])]}

    def known(**changes):
        arguments = {"key": same_key, "operation": "SuspendOrganisation", "request": request}
        with Session(system.session.get_bind()) as session:
            return service.known(session, system.actor, **arguments | changes)

    assert known() is None
    sent = system.submit(ids, same_key)
    calls = len(system.ledger.calls)
    assert known() == service.Outcome(sent.entity_id, "COMMITTED", sent.tx_id, replayed=True)
    assert known(key=uuid.uuid4()) is None
    for change in ({"request": {}}, {"operation": "ApproveOrganisation"}):
        with pytest.raises(ApiError) as refused:
            known(**change)
        assert refused.value.code == "IDEMPOTENCY_MISMATCH"

    system.ledger.answer = refusal(409, "INVALID_STATE")
    failed_key = uuid.uuid4()
    with pytest.raises(ApiError):
        system.submit(ids, failed_key)
    with pytest.raises(ApiError) as refused:
        known(key=failed_key)
    assert refused.value.code == "INVALID_STATE"
    assert len(system.ledger.calls) == calls + 1


@pytest.mark.parametrize(
    "fault", [OperationalError("UPDATE", {}, Exception("gone")), RuntimeError("a bug")]
)
def test_a_failed_warning_does_not_let_a_repeat_suggest_a_new_key(system, monkeypatch, fault):
    """The ledger holds the write, the row says NOT_ON_LEDGER, and correcting it failed too."""

    def failed_meanwhile(call):
        with Session(system.session.get_bind()) as other:
            row = other.scalars(select(BlockchainTransaction)).one()
            service.settle(
                other, row.id, row.function_name, "FAILED",
                error_code=service.NOT_ON_LEDGER,
            )  # fmt: skip
        return system.ledger.succeed(call)

    def broken(*args):
        raise fault

    system.ledger.answer = failed_meanwhile
    headers = key()
    with monkeypatch.context() as patch:
        patch.setattr(service, "mark_for_operator", broken)
        assert system.register(headers).json()["code"] == "OPERATOR_CHECK_NEEDED"
    again = system.register(headers)
    assert (again.status_code, again.json()["code"]) == (409, "NOT_ON_LEDGER")
    assert "new Idempotency-Key" not in again.json()["message"]
    assert "operator" in again.json()["message"]
