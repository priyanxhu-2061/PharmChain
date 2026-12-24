"""Registering units and returning their labels once.

The codes in these answers belong to fake units and a fake pepper. Even so no assertion here
compares them directly, so that a failing test does not print one.
"""

import logging
import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import httpx
import pytest
from conftest import SIGN, FakeLedger, browser, log_in, make_user, refusal
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from test_batches import BATCHES, MAKER, NEW_KEY, body, key, make_medicine, stopped

from app import reconcile, seed
from app.core import codes
from app.core.config import get_settings
from app.core.db import get_engine
from app.core.hashing import unit_hash
from app.models import (
    AuditLog,
    Base,
    BlockchainTransaction,
    Medicine,
    MedicineBatch,
    MedicineUnit,
    Organisation,
    PepperVersion,
    ScratchVerifier,
    UnitGroup,
)
from app.schemas.units import LabelOut
from app.services import ledger as service
from app.services import units

REGISTER = "RegisterMedicineUnits"
LOST = refusal(504, "COMMIT_UNKNOWN", txId="tx-lost")


def when(operation: str, answer):
    """An "answer" for FakeLedger that changes this operation only."""
    usual = FakeLedger()
    return lambda call: (answer if call.operation == operation else usual.succeed)(call)


@pytest.fixture
def system(live):
    """A signed-in manufacturer with one committed batch, on real, separate sessions."""
    app, fake, db = live
    user = make_user(db, MAKER)
    medicine_id = make_medicine(db, user.organisation_id).id
    make_user(db, "clerk@regulator.medishield.example", "RegulatorMSP", "REGULATOR")
    client = browser(app)
    log_in(client, MAKER)
    batch_id = client.post(BATCHES, json=body(medicine_id), headers=key()).json()["id"]
    fake.calls.clear()

    class System:
        ledger, session, api, batch = fake, db, app, batch_id
        medicine, user_id = medicine_id, user.id
        maker = client

        def register(self, count=3, headers=None, batch=None, client=client):
            return client.post(
                f"{BATCHES}/{batch or self.batch}/units",
                json={"count": count},
                headers=headers or key(),
            )

        def stored(self, table) -> list:
            db.rollback()
            db.expire_all()
            return db.scalars(select(table)).all()

        def row(self) -> BlockchainTransaction:
            (row,) = [r for r in self.stored(BlockchainTransaction) if r.function_name == REGISTER]
            return row

        def counts(self) -> tuple[int, int, int]:
            return tuple(len(self.stored(t)) for t in (UnitGroup, MedicineUnit, ScratchVerifier))

        def operations(self) -> list[str]:
            return [call.operation for call in fake.calls]

        def reconcile(self, answer) -> int:
            db.rollback()
            db.execute(
                update(BlockchainTransaction).values(created_at=func.now() - timedelta(minutes=6))
            )
            db.commit()
            fake.answer = answer
            with Session(db.get_bind()) as session:
                return reconcile.reconcile(session, fake.client())

    return System()


def nothing_recorded(system) -> bool:
    transactions = {row.function_name for row in system.stored(BlockchainTransaction)}
    audit = {row.action for row in system.stored(AuditLog)}
    return (
        system.counts() == (0, 0, 0)
        and REGISTER not in transactions
        and "units.register" not in audit
    )


def label_count(response) -> int | None:
    labels = response.json()["labels"]
    return None if labels is None else len(labels)


def code_of(response) -> tuple[int, str]:
    """Not the body: after a mistake of ours it could hold labels."""
    return response.status_code, response.json().get("code")


# --- What is stored, sent and returned ---


@pytest.mark.parametrize("count", [1, 100])
def test_committed_units_match_their_labels_and_the_ledger(system, count):
    response = system.register(count)
    answer = response.json()
    assert response.status_code == 201
    names = set(answer)
    assert names == {"groupId", "status", "txId", "unitCodes", "labels", "message"}
    assert answer["message"] is None
    row = system.row()
    assert (answer["status"], answer["txId"]) == ("COMMITTED", row.tx_id)
    assert (row.status, row.entity_type, row.entity_id) == (
        "COMMITTED", "unit_group", answer["groupId"],
    )  # fmt: skip

    (group,), stored = system.stored(UnitGroup), system.stored(MedicineUnit)
    assert (str(group.id), str(group.batch_id), group.created_by, group.size) == (
        answer["groupId"], system.batch, system.user_id, count,
    )  # fmt: skip
    assert len(stored) == count and len(answer["unitCodes"]) == count
    assert {unit.unit_code for unit in stored} == set(answer["unitCodes"])
    maker = system.session.scalar(
        select(Organisation.id).where(Organisation.msp_id == "ManufacturerMSP")
    )
    for unit in stored:
        assert (unit.group_id, str(unit.batch_id)) == (group.id, system.batch)
        assert (unit.owner_id_cache, unit.status_cache) == (maker, "REGISTERED")
        assert unit.pending_tx_id is None and unit.synced_at is not None

    # One label for each unit, in the same order, whose code makes the stored verifier.
    labels = answer["labels"]
    assert [label["unitCode"] for label in labels] == answer["unitCodes"]
    assert {frozenset(label) for label in labels} == {
        frozenset({"unitCode", "qrText", "scratchCode"})
    }
    kept = {v.unit_id: v for v in system.stored(ScratchVerifier)}
    verifiers = {unit.unit_code: kept[unit.id] for unit in stored}
    assert {verifier.key_version for verifier in kept.values()} == {1}
    wrong = [
        label["unitCode"]
        for label in labels
        if codes.verifier(codes.pepper(), label["unitCode"], label["scratchCode"])
        != verifiers[label["unitCode"]].verifier
        or not re.fullmatch(r"[2-9A-HJ-NP-Z]{5}-[2-9A-HJ-NP-Z]{5}", label["scratchCode"])
        or label["qrText"]
        != f"https://localhost:5173/verify#payload-of-{label['unitCode']}.signature"
    ]
    assert wrong == []

    # What was signed, and what the ledger got.
    sign, sent = system.ledger.calls
    assert (sign.msp_id, sign.operation) == ("ManufacturerMSP", SIGN)
    assert sign.args["labels"] == [
        {"unitId": c, "medicineCode": "PCM-500", "batchNo": "B-1", "expiryDate": "2028-01-31"}
        for c in answer["unitCodes"]
    ]
    assert (sent.msp_id, sent.operation) == ("ManufacturerMSP", REGISTER)
    assert set(sent.args) == {"batchId", "unitsJson"} and sent.args["batchId"] == system.batch
    batch = system.session.get(MedicineBatch, uuid.UUID(system.batch))
    medicine = system.session.get(Medicine, system.medicine)
    hashes = {
        unit.unit_code: unit_hash(unit, batch, medicine, verifiers[unit.unit_code].verifier)
        for unit in system.stored(MedicineUnit)
    }
    assert {u.unit_code: u.data_hash for u in system.stored(MedicineUnit)} == hashes
    assert sent.args["unitsJson"] == [
        {"unitId": c, "dataHash": hashes[c]} for c in answer["unitCodes"]
    ]

    (entry,) = [e for e in system.stored(AuditLog) if e.action == "units.register"]
    assert (entry.user_id, entry.entity_type, entry.entity_id) == (
        system.user_id, "unit_group", answer["groupId"],
    )  # fmt: skip


def test_the_address_in_a_label_is_a_setting(system, monkeypatch):
    monkeypatch.setenv("VERIFY_URL", "https://check.example/v")
    get_settings.cache_clear()
    try:
        labels = system.register(1).json()["labels"]
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert labels[0]["qrText"].split("#")[0] == "https://check.example/v"


def test_no_connection_is_held_while_a_gateway_is_asked(system):
    seen = {}

    def look(call):
        seen[call.operation] = (get_engine().pool.checkedout(), system.counts())
        system.session.rollback()
        if call.operation == REGISTER:
            row = system.row()
            seen["row"] = row.status
            seen["locked"] = {u.pending_tx_id for u in system.stored(MedicineUnit)} == {row.id}
            seen["synced"] = {u.synced_at for u in system.stored(MedicineUnit)}
            system.session.rollback()
        return system.ledger.succeed(call)

    system.ledger.answer = look
    assert system.register(2).status_code == 201
    assert seen == {
        SIGN: (0, (0, 0, 0)),
        REGISTER: (0, (1, 2, 2)),
        "row": "PENDING",
        "locked": True,
        "synced": {None},
    }


def test_an_unknown_outcome_returns_the_labels_as_pending(system):
    system.ledger.answer = when(REGISTER, LOST)
    response = system.register()
    answer = response.json()
    assert (response.status_code, answer["status"], answer["txId"]) == (202, "PENDING", "tx-lost")
    assert label_count(response) == 3
    # Printed now, they would be worthless if the ledger turns out not to hold the units.
    assert "only once a repeat of this Idempotency-Key reports COMMITTED" in answer["message"]
    row = system.row()
    assert row.status == "PENDING" and system.counts() == (1, 3, 3)
    stored = system.stored(MedicineUnit)
    # Locked, and not said to be on the ledger.
    assert {(unit.pending_tx_id, unit.synced_at) for unit in stored} == {(row.id, None)}


def test_a_commit_that_cannot_be_recorded_still_returns_the_labels(system, monkeypatch):
    def broken(*args, **kwargs):
        raise OperationalError("UPDATE", {}, Exception("gone"))

    monkeypatch.setattr(service, "settle", broken)
    response = system.register()
    assert (response.status_code, response.json()["status"]) == (202, "PENDING")
    assert label_count(response) == 3


def test_nothing_is_read_after_the_ledger_was_asked(system, monkeypatch):
    def gone(*args):
        raise RuntimeError("a bug")

    def then_no_settings(call):
        if call.operation == REGISTER:
            monkeypatch.setattr(units, "get_settings", gone)
        return system.ledger.succeed(call)

    system.ledger.answer = then_no_settings
    response = system.register()
    assert response.status_code == 201 and label_count(response) == 3


# --- Repeated keys ---


@pytest.mark.parametrize("answer, status", [(None, 201), (LOST, 202)])
def test_a_repeated_key_gives_the_same_units_without_labels(system, answer, status):
    system.ledger.answer = when(REGISTER, answer) if answer else system.ledger.succeed
    headers = key()
    first = system.register(headers=headers)
    calls = len(system.ledger.calls)
    again = system.register(headers=headers)
    assert first.status_code == again.status_code == status
    assert label_count(again) is None
    message = again.json()["message"]
    assert "labels are shown only once" in message and "make new units" in message
    settled = "the units stay registered" in message
    assert settled == (status == 201) and ("not settled yet" in message) == (status == 202)
    same = ["groupId", "status", "txId", "unitCodes"]
    assert [again.json()[k] for k in same] == [first.json()[k] for k in same]
    assert len(system.ledger.calls) == calls and system.counts() == (1, 3, 3)


def test_a_key_used_for_another_request_gives_409(system):
    headers = key()
    system.register(headers=headers)
    calls = len(system.ledger.calls)
    assert code_of(system.register(4, headers)) == (409, "IDEMPOTENCY_MISMATCH")
    # Even for a batch that is not there: the key is looked at first.
    assert code_of(system.register(3, headers, uuid.uuid4())) == (409, "IDEMPOTENCY_MISMATCH")
    assert len(system.ledger.calls) == calls


@pytest.mark.parametrize("looks", [1, 2], ids=["before signing", "before saving"])
def test_two_requests_with_one_key_give_one_set_of_labels(system, monkeypatch, looks):
    """Both have looked for the key that many times before either goes on."""
    other = browser(system.api)
    log_in(other, MAKER)
    together, seen = threading.Barrier(2, timeout=10), threading.local()
    look_up = service.by_key

    def look_up_together(session, own_key):
        found = look_up(session, own_key)
        seen.count = getattr(seen, "count", 0) + 1
        if seen.count == looks:
            together.wait()
        return found

    monkeypatch.setattr(service, "by_key", look_up_together)
    headers = key()
    with ThreadPoolExecutor(2) as pool:
        answers = list(
            pool.map(lambda c: system.register(headers=headers, client=c), [system.maker, other])
        )
    # The loser finds the winner's row, still PENDING or already COMMITTED.
    assert sorted(a.status_code for a in answers) in ([201, 201], [201, 202])
    with_labels = [a.json() for a in answers if a.json()["labels"] is not None]
    how_many = len(with_labels)
    assert how_many == 1
    assert answers[0].json()["groupId"] == answers[1].json()["groupId"]
    assert answers[0].json()["unitCodes"] == answers[1].json()["unitCodes"]
    assert sorted(system.operations()) == [REGISTER, SIGN, SIGN]
    assert system.counts() == (1, 3, 3)
    # The labels returned are those of the units that were kept.
    kept = {
        unit.unit_code: verifier.verifier
        for unit in system.stored(MedicineUnit)
        for verifier in system.stored(ScratchVerifier)
        if verifier.unit_id == unit.id
    }
    wrong = [
        label["unitCode"]
        for label in with_labels[0]["labels"]
        if codes.verifier(codes.pepper(), label["unitCode"], label["scratchCode"])
        != kept[label["unitCode"]]
    ]
    assert wrong == []


def test_a_repeat_whose_group_has_just_been_removed_gets_the_failure(system, monkeypatch):
    system.ledger.answer = when(REGISTER, LOST)
    headers = key()
    assert system.register(headers=headers).status_code == 202
    real = service.known

    def then_reconcile(*args, **kwargs):
        outcome = real(*args, **kwargs)
        assert system.reconcile(refusal(404, "NOT_FOUND")) == 0
        return outcome

    monkeypatch.setattr(service, "known", then_reconcile)
    assert code_of(system.register(headers=headers)) == (409, "NOT_ON_LEDGER")


# --- Refusals ---


@pytest.mark.parametrize(
    "answer, status, code",
    [
        (refusal(409, "RECALLED"), 409, "RECALLED"),
        (refusal(409, "EXPIRED"), 409, "EXPIRED"),
        (refusal(403, "ORG_NOT_APPROVED"), 403, "ORG_NOT_APPROVED"),
        (stopped, 503, "LEDGER_UNAVAILABLE"),
    ],
)
def test_a_refused_registration_leaves_only_its_row(system, answer, status, code):
    system.ledger.answer = when(REGISTER, answer)
    headers = key()
    response = system.register(headers=headers)
    assert code_of(response) == (status, code)
    names = set(response.json())
    assert names == {"code", "message"}
    assert system.counts() == (0, 0, 0)
    row = system.row()
    assert (row.status, row.error_code) == ("FAILED", code)
    # Repeated for ever, and nothing more is signed or sent.
    calls = len(system.ledger.calls)
    assert code_of(system.register(headers=headers)) == (status, code)
    assert len(system.ledger.calls) == calls


@pytest.mark.parametrize(
    "answer, status, code",
    [
        (refusal(409, "NO_LABEL_KEY"), 409, "NO_LABEL_KEY"),
        (refusal(409, "LABEL_KEY_MISMATCH"), 409, "LABEL_KEY_MISMATCH"),
        (refusal(401, "INVALID_TOKEN"), 502, "GATEWAY_ERROR"),
        # Not LEDGER_UNAVAILABLE: with that code the failure is recorded and the key used up.
        (stopped, 503, "LABELS_UNAVAILABLE"),
        (refusal(503, "LEDGER_UNAVAILABLE"), 503, "LABELS_UNAVAILABLE"),
        (lambda call: httpx.Response(200, json={"signed": []}), 503, "LABELS_UNAVAILABLE"),
    ],
)
def test_without_signatures_nothing_is_recorded_and_the_key_stays_free(
    system, answer, status, code
):
    system.ledger.answer = when(SIGN, answer)
    headers = key()
    response = system.register(headers=headers)
    assert code_of(response) == (status, code)
    # Nothing was recorded, so the same key may be used again.
    assert NEW_KEY not in response.json()["message"]
    assert system.operations() == [SIGN] and nothing_recorded(system)
    system.ledger.answer = system.ledger.succeed
    again = system.register(headers=headers)
    assert again.status_code == 201 and label_count(again) == 3


def test_a_batch_that_is_not_on_the_ledger_yet_is_refused(system):
    system.ledger.answer = LOST
    pending = system.maker.post(BATCHES, json=body(system.medicine, "B-2"), headers=key())
    assert pending.status_code == 202
    system.ledger.calls.clear()
    system.ledger.answer = system.ledger.succeed
    assert code_of(system.register(batch=pending.json()["id"])) == (409, "BATCH_NOT_READY")
    assert system.ledger.calls == [] and nothing_recorded(system)


def test_a_committed_batch_with_another_change_pending_may_get_units(system):
    # As a requested recall will lock it: whether it still allows units is for the contract.
    row_id = system.session.scalar(select(BlockchainTransaction.id))
    system.session.execute(update(MedicineBatch).values(pending_tx_id=row_id))
    system.session.commit()
    assert system.register().status_code == 201


def test_a_batch_removed_while_the_labels_are_signed_records_nothing(system):
    def remove(call):
        if call.operation == SIGN:
            with Session(system.session.get_bind()) as other:
                other.execute(text("DELETE FROM medicine_batches"))
                other.commit()
        return system.ledger.succeed(call)

    system.ledger.answer = remove
    assert code_of(system.register()) == (404, "NOT_FOUND")
    assert system.operations() == [SIGN] and nothing_recorded(system)


def test_another_manufacturers_batch_does_not_exist(system):
    make_user(system.session, "clerk@rival.example", "RivalMSP", "MANUFACTURER")
    rival = browser(system.api)
    log_in(rival, "clerk@rival.example")
    assert code_of(system.register(client=rival)) == (404, "NOT_FOUND")
    assert code_of(system.register(batch=uuid.uuid4())) == (404, "NOT_FOUND")
    assert system.ledger.calls == [] and nothing_recorded(system)


@pytest.mark.parametrize("role", ["REGULATOR", "DISTRIBUTOR", "PHARMACY"])
def test_only_a_manufacturer_registers_units(system, role):
    make_user(system.session, f"{role.lower()}@x.example", f"{role.title()}MSP", role)
    other = browser(system.api)
    log_in(other, f"{role.lower()}@x.example")
    assert code_of(system.register(client=other)) == (403, "FORBIDDEN")
    assert system.ledger.calls == [] and nothing_recorded(system)


@pytest.mark.parametrize(
    "sent",
    [{"count": 0}, {"count": 101}, {"count": "3"}, {"count": 1.5}, {"count": True}, {},
     {"count": 3, "size": 3}],
)  # fmt: skip
def test_a_wrong_count_is_refused(system, sent):
    response = system.maker.post(f"{BATCHES}/{system.batch}/units", json=sent, headers=key())
    assert code_of(response) == (400, "INVALID_INPUT")
    response = system.maker.post(f"{BATCHES}/{system.batch}/units", json={"count": 3})
    assert code_of(response) == (400, "INVALID_INPUT")
    assert system.ledger.calls == [] and nothing_recorded(system)


# --- The pepper, asked again at each registration ---


def test_a_wrong_pepper_makes_no_labels(system, monkeypatch, caplog):
    """As when the database was down at start, so that the API could not compare then."""
    monkeypatch.setattr(codes, "pepper", lambda: b"another-obviously-fake-pepper-for-tests")
    assert code_of(system.register()) == (500, "WRONG_PEPPER")
    assert system.ledger.calls == [] and nothing_recorded(system)
    assert "PEPPER_PATH" in caplog.text and "obviously" not in caplog.text


def test_the_first_registration_stores_a_missing_check_value(system):
    system.session.execute(text("DELETE FROM pepper_versions"))
    system.session.commit()
    assert system.register().status_code == 201
    (row,) = system.stored(PepperVersion)
    assert row.check_value == codes.check_value(codes.pepper())


# --- Secrecy ---


@pytest.mark.parametrize("how", ["committed", "pending", "refused", "signing fails", "crash"])
def test_no_scratch_code_is_kept_or_logged(system, monkeypatch, caplog, capfd, how):
    caplog.set_level(logging.DEBUG)
    made, new_code = [], codes.new_scratch_code
    monkeypatch.setattr(codes, "new_scratch_code", lambda: made.append(new_code()) or made[-1])
    if how == "crash":

        def crash(*args, **kwargs):
            raise RuntimeError("a bug")

        monkeypatch.setattr(service, "submit", crash)
        response = browser_that_shows_500(system).post(
            f"{BATCHES}/{system.batch}/units", json={"count": 3}, headers=key()
        )
        assert code_of(response) == (500, "INTERNAL")
    else:
        system.ledger.answer = {
            "committed": system.ledger.succeed,
            "pending": when(REGISTER, LOST),
            "refused": when(REGISTER, refusal(409, "RECALLED")),
            "signing fails": when(SIGN, stopped),
        }[how]
        response = system.register()
    assert len(made) == 3  # so that the search below cannot pass for want of codes

    places = {"logs": caplog.text, "output": "".join(capfd.readouterr())}
    places["gateway"] = "\n".join(call.sent for call in system.ledger.calls)
    if how not in ("committed", "pending"):
        places["answer"] = response.text
    system.session.rollback()
    for table in Base.metadata.tables:
        rows = system.session.scalars(text(f"SELECT t::text FROM {table} t")).all()
        places[table] = "\n".join(rows)
    leaks = [
        place
        for place, content in places.items()
        for code in made
        for form in (code, codes.normalise(code), codes.normalise(code).encode().hex())
        if form.lower() in content.lower()
    ]
    assert leaks == []


def browser_that_shows_500(system):
    """The test client normally raises what crashed; a real server logs it and answers."""
    client = TestClient(system.api, base_url="https://testserver", raise_server_exceptions=False)
    log_in(client, MAKER)
    return client


def test_a_label_does_not_show_its_code_when_printed():
    label = LabelOut(unit_code="U", qr_text="Q", scratch_code="FAKE2-FAKE3")
    assert "FAKE" not in repr(label) and "FAKE" not in str(label)
    with pytest.raises(ValueError) as wrong:
        LabelOut(unit_code="U", qr_text="Q", scratch_code=["FAKE2-FAKE3"])
    assert "FAKE" not in str(wrong.value)


def test_no_answer_of_this_route_may_be_cached(system):
    headers = key()
    answers = [
        system.register(headers=headers),
        system.register(headers=headers),
        system.register(0),
        system.register(batch=uuid.uuid4()),
        browser(system.api).post(f"{BATCHES}/{system.batch}/units", json={"count": 1}),
    ]
    system.ledger.answer = when(REGISTER, LOST)
    answers.append(system.register())
    system.ledger.answer = when(REGISTER, refusal(409, "RECALLED"))
    answers.append(system.register())
    assert [a.status_code for a in answers] == [201, 201, 400, 404, 401, 202, 409]
    assert {a.headers.get("cache-control") for a in answers} == {"no-store"}


# --- Reconcile ---


def test_reconcile_settles_a_registration_from_one_unit(system):
    system.ledger.answer = when(REGISTER, LOST)
    assert system.register().status_code == 202
    unit = min(system.stored(MedicineUnit), key=lambda each: each.unit_code)
    unit_code, data_hash = unit.unit_code, unit.data_hash
    system.ledger.calls.clear()
    assert (
        system.reconcile(
            lambda call: httpx.Response(200, json={"result": {"dataHash": data_hash}, "txId": None})
        )
        == 0
    )
    assert {(c.operation, c.args["unitId"]) for c in system.ledger.calls} == {
        ("VerifyMedicine", unit_code)
    }
    assert system.row().status == "COMMITTED"
    for unit in system.stored(MedicineUnit):
        assert unit.pending_tx_id is None and unit.synced_at is not None


def test_reconcile_removes_units_that_the_ledger_does_not_hold(system):
    system.ledger.answer = when(REGISTER, LOST)
    assert system.register().status_code == 202
    assert system.reconcile(refusal(404, "NOT_FOUND")) == 0
    row = system.row()
    assert (row.status, row.error_code) == ("FAILED", "NOT_ON_LEDGER")
    assert system.counts() == (0, 0, 0) and len(system.stored(MedicineBatch)) == 1


def test_reconcile_leaves_units_whose_hash_differs(system, capsys):
    system.ledger.answer = when(REGISTER, LOST)
    assert system.register().status_code == 202
    other = httpx.Response(200, json={"result": {"dataHash": "0" * 64}, "txId": None})
    assert system.reconcile(lambda call: other) == 1
    assert "MISMATCH" in capsys.readouterr().out
    assert system.row().status == "PENDING" and system.counts() == (1, 3, 3)


def test_only_the_refused_group_is_removed(system):
    assert system.register(2).status_code == 201
    system.ledger.answer = when(REGISTER, refusal(409, "RECALLED"))
    assert system.register(3).status_code == 409
    assert system.counts() == (1, 2, 2)


def test_the_commands_do_not_need_the_pepper(system, monkeypatch):
    system.ledger.answer = when(REGISTER, LOST)
    assert system.register().status_code == 202
    monkeypatch.delenv("PEPPER_PATH")
    get_settings.cache_clear()
    codes.pepper.cache_clear()
    try:
        assert system.reconcile(refusal(404, "NOT_FOUND")) == 0
        seed.seed(system.session)
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
        codes.pepper.cache_clear()
    assert system.counts() == (0, 0, 0)
