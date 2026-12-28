"""The one use of a scratch code: POST /api/v1/verify/redeem. Nobody is signed in."""

import base64
import hashlib
import json
import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import get_args

import httpx
import jwt
import psycopg
import pytest
from conftest import FakeLedger, refusal
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session
from test_batches import key, stopped
from test_migrate import role_engine as role_engine  # a fixture
from test_verify import (
    BATCH_READ,
    DEVICE,
    KEY_READ,
    OTHER_KEY,
    UNIT,
    UNIT_READ,
    Pack,
    code_of,
    signed,
    today,
)
from test_verify import broken_insert as broken_insert  # a fixture

from app.core.db import get_engine
from app.main import create_app
from app.models import (
    AuditLog,
    BlockchainTransaction,
    Investigation,
    Medicine,
    MedicineUnit,
    Organisation,
    PepperVersion,
    Redemption,
    Sale,
    ScanRecord,
    SuspiciousActivity,
    User,
)
from app.schemas.verify import CheckResult, RedeemRequest
from app.services import alerts, redemption, verification
from app.services import ledger as service
from app.services.effects import RECORD_SALE, REDEEM

PATH = "/api/v1/verify/redeem"
RIGHT, WRONG = "ABCDE-FGHJK", "ABCDE-FGHJL"
OTHER_DEVICE = base64.urlsafe_b64encode(bytes(range(32))).decode().rstrip("=")
# The stored form of four other devices.
A, B, C, D = (letter * 64 for letter in "abcd")
UNKNOWN = refusal(504, "COMMIT_UNKNOWN", txId="tx-unknown")


class SoldPack(Pack):
    """Its pretended ledger uses the code once, as the contract does."""

    def answer(self, call):
        if call.operation == REDEEM:
            return self.instead.get(REDEEM, self.contract)(call)
        return super().answer(call)

    def contract(self, call):
        if self.unit["status"] == "REDEEMED":
            return refusal(409, "ALREADY_REDEEMED")(call)
        if self.unit["status"] != "SOLD":
            return refusal(409, "NOT_SOLD")(call)
        if self.unit["recallStatus"] == "RECALLED":
            return refusal(409, "RECALLED")(call)
        self.unit["status"] = "REDEEMED"
        return httpx.Response(200, json={"result": None, "txId": f"tx-{uuid.uuid4()}"})

    def post(self, code=RIGHT, device=DEVICE, headers=None, label=None):
        body = {"label": label or signed(self.printed), "device": device, "code": code}
        return self.client.post(PATH, json=body, headers=headers or key())

    def redeem(self, *args, **more) -> str:
        """The result, after checking what every answer has in common."""
        response = self.post(*args, **more)
        answer = response.json()
        assert response.status_code == (202 if answer.get("result") == "WAITING" else 200), answer
        used = answer["result"] in ("ALREADY_USED", "ALREADY_CHECKED")
        assert used or answer["firstUsedAt"] is None
        assert answer["result"] == "PASSED" or answer["unusualActivity"] is False
        self.last = answer
        return answer["result"]

    def writes(self) -> int:
        return self.operations().count(REDEEM)

    def rows(self, table) -> list:
        self.db.rollback()
        self.db.expire_all()
        return self.db.scalars(select(table)).all()

    def transactions(self) -> list[tuple]:
        rows = sorted(self.rows(BlockchainTransaction), key=lambda row: row.created_at)
        return [(row.status, row.error_code) for row in rows]

    def state(self) -> tuple[str, bool]:
        (unit,) = self.rows(MedicineUnit)
        return unit.status_cache, unit.pending_tx_id is not None

    def last_scan(self) -> tuple[str, str, str]:
        scan = self.scans()[-1]
        return scan.stage, scan.code_result, scan.result

    def lose_the_answer(self, sent: bool) -> None:
        """The next write: done or not, nobody learns of it."""

        def answer(call):
            del self.instead[REDEEM]
            if sent:
                self.contract(call)
            return UNKNOWN(call)

        self.instead[REDEEM] = answer

    def fail_as_reconcile_does(self, code="NOT_ON_LEDGER") -> None:
        pending = [row for row in self.rows(BlockchainTransaction) if row.status == "PENDING"]
        (row_id,) = [row.id for row in pending]
        service.settle(self.db, row_id, REDEEM, "FAILED", error_code=code)

    def record_sale(self, status: str) -> None:
        """A sale in our records, which the regulator's peer may not have yet."""
        self.db.rollback()
        row = BlockchainTransaction(
            function_name=RECORD_SALE, entity_type="medicine_unit", entity_id=UNIT,
            idempotency_key=uuid.uuid4(), request_hash="0" * 64, status=status,
        )  # fmt: skip
        self.db.add(row)
        self.db.flush()
        seller = self.db.scalars(select(User).limit(1)).one()
        self.db.add(Sale(id=row.id, unit_id=self.unit_id, pharmacy_id=seller.organisation_id,
                         sold_by=seller.id))  # fmt: skip
        self.db.commit()

    def add(self, ago=0.0, device=A, stage="SCAN", code_result="NONE", result="READY") -> None:
        """A check so many minutes ago, straight into the table, so that nothing judges it."""
        self.db.rollback()
        self.db.add(
            ScanRecord(
                unit_id=self.unit_id, submitted_code=UNIT, device_hash=device, stage=stage,
                code_result=code_result, result=result, reference=uuid.uuid4().hex[:8],
                scanned_at=func.now() - timedelta(minutes=ago),
            )
        )  # fmt: skip
        self.db.commit()

    def close_case(self, closed_at=None, decision="NO_COPY_FOUND") -> uuid.UUID:
        """As Task 5 will: the open alerts go to the case."""
        self.db.rollback()
        person = self.db.scalar(select(User.id).limit(1))
        case = Investigation(
            unit_id=self.unit_id, opened_by=person, status="CLOSED", decision=decision,
            notes="n", closed_by=person,
            closed_at=func.clock_timestamp() if closed_at is None else closed_at,
        )  # fmt: skip
        self.db.add(case)
        self.db.flush()
        self.db.execute(
            update(SuspiciousActivity)
            .where(
                SuspiciousActivity.unit_id == self.unit_id,
                SuspiciousActivity.investigation_id.is_(None),
            )
            .values(investigation_id=case.id)
        )
        self.db.commit()
        return case.id


@pytest.fixture
def pack(live):
    return SoldPack(live)


# --- The code is used once ---


def test_the_right_code_passes_once(pack):
    pack.scan()
    seen = pack.scan().json()
    assert pack.redeem() == "PASSED"
    assert pack.last["pack"] == seen["pack"] and len(pack.last["reference"]) == 8
    assert set(pack.last) == set(seen)
    assert (pack.last["expired"], pack.last["recallRequested"]) == (False, False)
    assert pack.last["unusualActivity"] is False
    (row,) = pack.rows(BlockchainTransaction)
    assert (row.function_name, row.entity_type, row.entity_id, row.status) == (
        "RedeemUnit", "medicine_unit", UNIT, "COMMITTED",
    )  # fmt: skip
    (redemption,) = pack.rows(Redemption)
    assert (redemption.id, redemption.unit_id) == (row.id, pack.unit_id)
    assert redemption.device_hash == hashlib.sha256(f"device:{DEVICE}".encode()).hexdigest()
    assert pack.state() == ("REDEEMED", False)
    assert pack.last_scan() == ("REDEEM", "RIGHT", "PASSED")
    assert pack.scans()[-1].reference == pack.last["reference"]
    (call,) = [each for each in pack.ledger.calls if each.operation == REDEEM]
    assert (call.msp_id, call.args) == ("RegulatorMSP", {"unitId": UNIT})
    claims = jwt.decode(call.token, options={"verify_signature": False})
    assert (claims["sub"], claims["org"]) == ("service:verify", "RegulatorMSP")
    (entry,) = pack.rows(AuditLog)
    assert (entry.user_id, entry.action, entry.entity_type, entry.entity_id) == (
        None, "unit.redeem", "medicine_unit", UNIT,
    )  # fmt: skip


def test_the_same_device_is_told_that_it_checked_the_pack_before(pack):
    pack.redeem()
    (redemption,) = pack.rows(Redemption)
    assert pack.redeem() == "ALREADY_CHECKED"
    assert datetime.fromisoformat(pack.last["firstUsedAt"]) == redemption.redeemed_at
    assert pack.last_scan() == ("REDEEM", "RIGHT", "ALREADY_CHECKED")
    assert pack.writes() == 1


def test_another_device_is_told_that_the_code_was_used(pack):
    pack.redeem()
    (redemption,) = pack.rows(Redemption)
    assert pack.redeem(device=OTHER_DEVICE) == "ALREADY_USED"
    assert datetime.fromisoformat(pack.last["firstUsedAt"]) == redemption.redeemed_at
    assert pack.last["pack"] is not None
    assert pack.last_scan() == ("REDEEM", "RIGHT", "ALREADY_USED")
    assert pack.writes() == 1


def test_the_same_key_repeats_the_pass_for_its_own_device_only(pack):
    same = key()
    assert [pack.redeem(headers=same) for _ in range(2)] == ["PASSED", "PASSED"]
    assert pack.redeem(device=OTHER_DEVICE, headers=same) == "ALREADY_USED"
    assert pack.writes() == 1


def test_the_same_key_for_another_pack_is_refused(pack):
    same = key()
    pack.redeem(headers=same)
    # The same request in our records, but about another pack.
    pack.change(BlockchainTransaction, request_hash="0" * 64)
    pack.db.execute(delete(Redemption))
    pack.db.commit()
    pack.change(MedicineUnit, status_cache="SOLD")
    pack.unit["status"] = "SOLD"
    assert code_of(pack.post(headers=same)) == (409, "IDEMPOTENCY_MISMATCH")
    assert pack.writes() == 1 and pack.state() == ("SOLD", False)


def test_the_stored_key_is_not_the_one_a_regulator_would_get(pack):
    same = uuid.uuid4()
    pack.redeem(headers=key(same))
    (row,) = pack.rows(BlockchainTransaction)
    regulator = pack.db.scalar(select(Organisation.id).where(Organisation.msp_id == "RegulatorMSP"))
    assert row.idempotency_key not in (same, uuid.uuid5(regulator, str(same)))


@pytest.mark.parametrize("typed", ["abcdefghjk", " ab-cde fg hjk ", "ABCDEFGHJK"])
def test_the_code_may_be_typed_in_any_way(pack, typed):
    assert pack.redeem(typed) == "PASSED"


def test_the_database_role_of_the_api_may_do_all_of_it(role_engine, engine, caplog):
    app, ledger = create_app(), FakeLedger()
    app.state.gateway = ledger.client()
    with Session(engine) as owner:
        pack = SoldPack((app, ledger, owner))
        assert pack.redeem(WRONG) == "WRONG_CODE"
        pack.instead[REDEEM] = refusal(409, "CONFLICT")  # its redemption is removed again
        assert code_of(pack.post()) == (409, "CONFLICT")
        del pack.instead[REDEEM]
        pack.close_case(decision="SUSPECTED_COPY")
        same = key()
        for _ in range(2):
            assert pack.redeem(headers=same) == "PASSED" and pack.last["unusualActivity"] is True
        assert "unusual activity" not in caplog.text
        assert pack.redeem() == "ALREADY_CHECKED"
        assert pack.redeem(device=OTHER_DEVICE) == "ALREADY_USED"
        owner.rollback()


# --- Before the code is compared ---


@pytest.mark.parametrize("result", ["RECALLED", "RECORD_MISMATCH", "NOT_REGISTERED"])
@pytest.mark.parametrize("code", [RIGHT, WRONG])
def test_a_label_that_fails_ends_the_check_before_the_code(pack, result, code):
    """And the code stays unused."""
    if result == "RECALLED":
        pack.unit["recallStatus"] = "RECALLED"
    elif result == "RECORD_MISMATCH":
        pack.change(Medicine, brand_name="Calmol Extra")
    else:
        pack.instead[UNIT_READ] = refusal(404, "NOT_FOUND")
    assert pack.redeem(code) == result
    assert pack.last_scan() == ("REDEEM", "NONE", result)
    assert pack.writes() == 0 and pack.rows(Redemption) == []
    assert pack.state() == ("SOLD", False)


def test_an_unsigned_label_is_not_stored(pack):
    assert pack.redeem(label=signed(pack.printed, OTHER_KEY)) == "NOT_REGISTERED"
    assert pack.last["reference"] is None and pack.scans() == []


def test_an_expired_pack_passes_and_says_so(live):
    pack = SoldPack(live, expiry=today() - timedelta(days=1))
    assert pack.redeem() == "PASSED" and pack.last["expired"] is True
    assert pack.redeem(WRONG) == "WRONG_CODE" and pack.last["expired"] is True


def test_an_open_recall_request_does_not_stop_the_code(pack):
    pack.unit["recallStatus"] = "REQUESTED"
    assert pack.redeem() == "PASSED" and pack.last["recallRequested"] is True


@pytest.mark.parametrize(
    "code",
    ["", "ABCDE-FGHJ", "ABCDE-FGHJKL", "ABCDE-FGHJ0", "ABCDE-FGHJI", "ABCDE_FGHJK", "é" * 10,
     "A" * 5000, "ABCDE\nFGHJ"],
)  # fmt: skip
def test_a_code_of_the_wrong_form_is_refused_and_not_counted(pack, code):
    response = pack.post(code)
    assert code_of(response) == (422, "INVALID_INPUT")
    assert not code or code not in response.text
    assert pack.scans() == [] and pack.operations() == []


@pytest.mark.parametrize("change", [{"code": None}, {"code": 7}, {"code": ...}, {"more": "x"},
                                    {"device": "short"}])  # fmt: skip
def test_a_wrong_body_is_refused_without_quoting_it(pack, change):
    body = {"label": signed(pack.printed), "device": DEVICE, "code": RIGHT} | change
    body = {name: value for name, value in body.items() if value is not ...}
    response = pack.client.post(PATH, json=body, headers=key())
    assert response.json() == {"code": "INVALID_INPUT", "message": "the request is not valid"}
    assert response.status_code == 400 and pack.scans() == []


@pytest.mark.parametrize("headers", [{}, {"Idempotency-Key": "text"}])
def test_a_key_is_required(pack, headers):
    body = {"label": signed(pack.printed), "device": DEVICE, "code": RIGHT}
    response = pack.client.post(PATH, json=body, headers=headers)
    assert code_of(response) == (400, "INVALID_INPUT") and pack.operations() == []


# --- Wrong codes ---


def test_a_wrong_code_tells_nothing_about_the_sale(pack):
    answers = []
    for status in ("AT_PHARMACY", "SOLD", "REDEEMED"):
        pack.unit["status"] = status
        assert pack.redeem(WRONG) == "WRONG_CODE"
        answers.append({k: v for k, v in pack.last.items() if k not in ("reference", "checkedAt")})
    assert answers[0] == answers[1] == answers[2]
    assert pack.last_scan() == ("REDEEM", "WRONG", "WRONG_CODE")
    assert pack.writes() == 0


def test_after_ten_wrong_codes_even_the_right_one_must_wait(pack):
    for _ in range(9):
        assert pack.redeem(WRONG) == "WRONG_CODE"
    # The tenth attempt is still compared.
    assert pack.redeem(WRONG, device=OTHER_DEVICE) == "WRONG_CODE"
    assert pack.redeem(WRONG) == pack.redeem() == "TRY_LATER"
    assert pack.last_scan() == ("REDEEM", "NONE", "TRY_LATER")
    assert pack.last["pack"] is not None and pack.last["reference"]
    assert pack.writes() == 0
    # Attempts during the wait do not make it longer.
    pack.db.execute(
        text("UPDATE scan_records SET scanned_at = now() - interval '61 minutes' WHERE id ="
             " (SELECT min(id) FROM scan_records)")
    )  # fmt: skip
    pack.db.commit()
    assert pack.redeem() == "PASSED"


def test_the_hour_is_the_databases(pack):
    for _ in range(10):
        pack.redeem(WRONG)
    for minutes, result in [(59, "TRY_LATER"), (61, "PASSED")]:
        pack.change(ScanRecord, scanned_at=func.now() - timedelta(minutes=minutes))
        assert pack.redeem() == result


def test_only_wrong_codes_of_this_pack_count(pack):
    pack.redeem(WRONG)
    (scan,) = pack.scans()
    # Ten of another pack, and other checks of this one.
    for number in range(12):
        others = {"unit_id": None} if number < 10 else {"code_result": "RIGHT"}
        row = {
            "unit_id": pack.unit_id, "submitted_code": UNIT, "stage": "REDEEM",
            "code_result": "WRONG", "result": "WRONG_CODE", "reference": f"{number:08}",
        }  # fmt: skip
        pack.db.add(ScanRecord(**(row | others)))
    pack.db.commit()
    assert pack.redeem() == "PASSED"


@pytest.mark.parametrize("state", ["53100", "25006", "23514"])
def test_a_wrong_code_that_cannot_be_counted_is_not_answered(pack, broken_insert, caplog, state):
    broken_insert(f"RAISE USING ERRCODE = '{state}', MESSAGE = NEW.submitted_code")
    response = pack.post(WRONG)
    assert code_of(response) == (503, "DATABASE_UNAVAILABLE")
    assert UNIT not in caplog.text and state in caplog.text


def test_a_connection_lost_while_counting_a_wrong_code_gives_no_answer(pack, broken_insert):
    broken_insert("PERFORM pg_terminate_backend(pg_backend_pid())")
    assert code_of(pack.post(WRONG)) == (503, "DATABASE_UNAVAILABLE")


# --- The pepper ---


def test_another_pepper_is_our_fault_and_no_wrong_code(pack):
    known = pack.db.scalar(select(PepperVersion.check_value))
    pack.change(PepperVersion, check_value=bytes(32))
    try:
        assert code_of(pack.post()) == (500, "WRONG_PEPPER")
    finally:
        pack.change(PepperVersion, check_value=known)
    assert pack.scans() == [] and pack.redeem() == "PASSED"


def test_with_a_second_pepper_version_no_code_is_judged(pack):
    """The database role of the API may not read which version a verifier was made with."""
    pack.db.rollback()
    pack.db.add(PepperVersion(version=2, check_value=bytes(32)))
    pack.db.commit()
    try:
        response = pack.post()
        assert code_of(response) == (500, "WRONG_PEPPER")
        assert "restore the file" not in response.text  # the file is right
        assert pack.scans() == [] and pack.writes() == 0
    finally:
        pack.db.execute(delete(PepperVersion).where(PepperVersion.version == 2))
        pack.db.commit()


# --- The state on the ledger ---


@pytest.mark.parametrize("status", ["REGISTERED", "IN_TRANSIT", "AT_DISTRIBUTOR", "AT_PHARMACY"])
def test_before_the_sale_the_code_is_not_used_up(pack, status):
    pack.unit["status"] = status
    assert pack.redeem() == "NO_SALE"
    assert pack.last_scan() == ("REDEEM", "RIGHT", "NO_SALE")
    assert pack.writes() == 0 and pack.rows(Redemption) == []
    pack.unit["status"] = "SOLD"
    assert pack.redeem() == "PASSED"


@pytest.mark.parametrize("status", ["COMMITTED", "PENDING"])
def test_a_sale_that_the_regulators_peer_does_not_have_yet_is_not_denied(pack, status):
    pack.record_sale(status)
    pack.unit["status"] = "AT_PHARMACY"
    assert pack.redeem() == "WAITING"
    assert pack.last_scan() == ("REDEEM", "RIGHT", "WAITING") and pack.writes() == 0


def test_a_sold_pack_with_an_unsettled_change_waits(pack):
    """For example a second sale whose answer was lost."""
    pack.db.rollback()
    row = BlockchainTransaction(
        function_name=RECORD_SALE, entity_type="medicine_unit", entity_id=UNIT,
        idempotency_key=uuid.uuid4(), request_hash="0" * 64, status="PENDING",
    )  # fmt: skip
    pack.db.add(row)
    pack.db.commit()
    pack.change(MedicineUnit, pending_tx_id=row.id)
    assert pack.redeem() == "WAITING"
    assert pack.writes() == 0 and pack.rows(Redemption) == []


def test_a_redemption_that_we_know_nothing_of_is_a_use(pack):
    pack.unit["status"] = "REDEEMED"
    assert pack.redeem() == "ALREADY_USED" and pack.last["firstUsedAt"] is None
    assert pack.writes() == 0


@pytest.mark.parametrize("behind", ["SOLD", "AT_PHARMACY"])
def test_a_settled_use_counts_even_if_the_regulators_peer_is_behind(pack, behind):
    same = key()
    pack.redeem(headers=same)
    pack.unit["status"] = behind
    assert pack.redeem(headers=same) == "PASSED"
    assert pack.redeem() == "ALREADY_CHECKED" and pack.last["firstUsedAt"]
    assert pack.redeem(device=OTHER_DEVICE) == "ALREADY_USED" and pack.last["firstUsedAt"]
    assert pack.writes() == 1


# --- The answer of the ledger is lost ---


def test_the_connection_is_lost_after_the_commit(pack):
    same = key()
    pack.lose_the_answer(sent=True)
    assert pack.redeem(headers=same) == "WAITING"
    assert pack.last_scan() == ("REDEEM", "RIGHT", "WAITING")
    # Not settled here yet. The ledger shows it, and our record says whose it is.
    assert pack.transactions() == [("PENDING", None)]
    assert pack.redeem(headers=same) == "PASSED"
    assert pack.redeem() == "ALREADY_CHECKED" and pack.last["firstUsedAt"]
    assert pack.redeem(device=OTHER_DEVICE) == "ALREADY_USED"
    assert pack.writes() == 1


@pytest.mark.parametrize("device", [DEVICE, OTHER_DEVICE], ids=["same", "other"])
def test_a_use_that_was_never_sent_keeps_everyone_waiting_until_it_is_settled(pack, device):
    same = key()
    pack.lose_the_answer(sent=False)
    assert pack.redeem(headers=same) == "WAITING"
    assert pack.redeem(headers=same) == pack.redeem(device=device) == "WAITING"
    assert pack.writes() == 1
    pack.fail_as_reconcile_does()
    assert pack.redeem(device=device) == "PASSED"


def test_an_unsettled_use_whose_key_failed_is_answered_as_elsewhere(pack):
    same = key()
    pack.lose_the_answer(sent=False)
    pack.redeem(headers=same)
    pack.fail_as_reconcile_does()
    assert code_of(pack.post(headers=same)) == (409, "NOT_ON_LEDGER")
    assert pack.state() == ("SOLD", False)


@pytest.mark.parametrize("code", ["NOT_ON_LEDGER", "OPERATOR_CHECK_NEEDED"])
@pytest.mark.parametrize("device", [DEVICE, OTHER_DEVICE], ids=["same", "other"])
def test_a_use_that_is_failed_here_but_on_the_ledger_is_never_a_copy(pack, caplog, code, device):
    pack.lose_the_answer(sent=True)
    pack.redeem()
    pack.fail_as_reconcile_does(code)
    caplog.clear()
    assert pack.redeem(device=device) == "WAITING"
    (line,) = [each for each in caplog.records if each.levelno >= logging.ERROR]
    (row,) = pack.rows(BlockchainTransaction)
    assert str(row.id) in line.getMessage() and UNIT not in caplog.text
    assert pack.writes() == 1


def test_a_use_that_the_ledger_refused_is_no_doubt(pack):
    pack.instead[REDEEM] = refusal(409, "CONFLICT")
    pack.post()
    del pack.instead[REDEEM]
    pack.unit["status"] = "REDEEMED"
    assert pack.redeem() == "ALREADY_USED"


def test_a_use_that_is_in_doubt_is_not_given_to_a_later_unsettled_one(pack):
    """The first is FAILED here but on the ledger, and the peer was behind for the second."""
    pack.lose_the_answer(sent=False)
    pack.redeem()
    pack.fail_as_reconcile_does()
    same = key()
    pack.lose_the_answer(sent=False)
    pack.redeem(device=OTHER_DEVICE, headers=same)
    pack.unit["status"] = "REDEEMED"
    assert pack.redeem() == "WAITING"
    assert pack.redeem(device=OTHER_DEVICE, headers=same) == "WAITING"


def test_a_later_use_that_is_settled_ends_the_doubt(pack):
    pack.lose_the_answer(sent=False)
    pack.redeem()
    pack.fail_as_reconcile_does()
    assert pack.redeem() == "PASSED"
    assert pack.redeem() == "ALREADY_CHECKED"
    assert pack.redeem(device=OTHER_DEVICE) == "ALREADY_USED"


def test_the_ledger_has_it_but_reconcile_was_first(pack, caplog):
    """submit() finds its own row FAILED after the commit."""

    def settled_meanwhile(call):
        with Session(get_engine()) as session:
            row_id = session.scalar(select(BlockchainTransaction.id))
            service.settle(session, row_id, REDEEM, "FAILED", error_code="NOT_ON_LEDGER")
        return pack.contract(call)

    pack.instead[REDEEM] = settled_meanwhile
    assert pack.redeem() == "WAITING"
    assert pack.transactions() == [("FAILED", "OPERATOR_CHECK_NEEDED")]


# --- The contract refuses ---


def refuse_and(pack, code, **now):
    """The contract refuses, and the pack is found changed when it is read again."""

    def answer(call):
        pack.unit |= now
        return refusal(409, code)(call)

    pack.instead[REDEEM] = answer


@pytest.mark.parametrize(
    "code, now, result",
    [
        ("ALREADY_REDEEMED", {"status": "REDEEMED"}, "ALREADY_USED"),
        ("CONFLICT", {"status": "REDEEMED"}, "ALREADY_USED"),
        ("RECALLED", {"recallStatus": "RECALLED"}, "RECALLED"),
        ("CONFLICT", {"recallStatus": "RECALLED"}, "RECALLED"),
        ("NOT_SOLD", {"status": "AT_PHARMACY"}, "NO_SALE"),
        # The peer that is read is behind the ones that refused. Asked again, it will know.
        ("ALREADY_REDEEMED", {}, "WAITING"),
        ("RECALLED", {}, "WAITING"),
    ],
)
def test_after_a_refusal_the_ledger_is_read_once_more(pack, code, now, result):
    refuse_and(pack, code, **now)
    assert pack.redeem() == result
    assert pack.last_scan() == ("REDEEM", "RIGHT", result)
    assert pack.operations() == [KEY_READ, UNIT_READ, BATCH_READ, REDEEM, UNIT_READ]
    assert pack.transactions() == [("FAILED", code)]
    assert pack.rows(Redemption) == [] and pack.state() == ("SOLD", False)


@pytest.mark.parametrize("code", ["CONFLICT", "NOT_SOLD"])
def test_a_refusal_that_a_second_try_can_pass_says_so(pack, code):
    """Under this key the refusal is recorded, so WAITING would last for ever."""
    refuse_and(pack, code)
    same = key()
    assert code_of(pack.post(headers=same)) == (409, code)
    assert code_of(pack.post(headers=same)) == (409, code)
    del pack.instead[REDEEM]
    assert pack.redeem() == "PASSED"


def fail_to_record(monkeypatch, times, first=None):
    """The outcome of a write cannot be recorded, this many times."""
    real, left = service.settle, [times]

    def settle(session, row_id, *args, **more):
        if left[0] == 0:
            return real(session, row_id, *args, **more)
        left[0] -= 1
        if first:
            real(session, row_id, REDEEM, *first)
        raise OperationalError("UPDATE", {}, psycopg.OperationalError("lost"))

    monkeypatch.setattr(service, "settle", settle)


# How the first recording fails: undone, or applied although it raised.
@pytest.mark.parametrize("first", [None, ("FAILED", None, "ALREADY_REDEEMED")])
def test_a_refused_use_that_was_not_recorded_is_never_a_pass(pack, monkeypatch, first):
    """The ledger knows of a use that our records do not have."""
    refuse_and(pack, "ALREADY_REDEEMED", status="REDEEMED")
    fail_to_record(monkeypatch, 1, first)
    same = key()
    assert pack.redeem(headers=same) == "ALREADY_USED"
    assert pack.redeem(headers=same) == pack.redeem() == "ALREADY_USED"
    assert pack.redeem(device=OTHER_DEVICE) == "ALREADY_USED"
    assert pack.last["firstUsedAt"] is None
    assert pack.transactions() == [("FAILED", "ALREADY_REDEEMED")]
    assert pack.rows(Redemption) == [] and pack.state() == ("SOLD", False)


@pytest.mark.parametrize("code, expected", [("RECALLED", (202, "WAITING")),
                                            ("CONFLICT", (409, "CONFLICT")),
                                            ("NOT_SOLD", (409, "NOT_SOLD"))])  # fmt: skip
def test_any_refusal_is_recorded_at_the_second_try(pack, monkeypatch, code, expected):
    refuse_and(pack, code)
    fail_to_record(monkeypatch, 1)
    response = pack.post()
    answer = response.json()
    assert (response.status_code, answer.get("code") or answer["result"]) == expected
    assert pack.transactions() == [("FAILED", code)]
    assert pack.rows(Redemption) == [] and pack.state() == ("SOLD", False)


def test_a_refusal_that_cannot_be_recorded_gives_no_result(pack, monkeypatch, caplog):
    refuse_and(pack, "ALREADY_REDEEMED", status="REDEEMED")
    fail_to_record(monkeypatch, 2)
    assert code_of(pack.post()) == (503, "DATABASE_UNAVAILABLE")
    assert pack.transactions() == [("PENDING", None)] and pack.scans() == []
    assert UNIT not in caplog.text


def test_a_refused_use_that_was_settled_as_done_meanwhile_gives_no_result(pack, monkeypatch):
    refuse_and(pack, "ALREADY_REDEEMED", status="REDEEMED")
    fail_to_record(monkeypatch, 1, first=("COMMITTED",))
    assert code_of(pack.post()) == (503, "DATABASE_UNAVAILABLE")


def test_the_key_of_one_device_says_nothing_to_another(pack):
    refuse_and(pack, "CONFLICT")
    same = key()
    pack.post(headers=same)
    del pack.instead[REDEEM]
    assert pack.redeem(device=OTHER_DEVICE, headers=same) == "PASSED"


def test_a_recall_request_made_meanwhile_is_told(pack):
    refuse_and(pack, "ALREADY_REDEEMED", status="REDEEMED", recallStatus="REQUESTED")
    pack.redeem()
    assert pack.last["recallRequested"] is True


@pytest.mark.parametrize(
    "answer, expected",
    [
        (stopped, (503, "LEDGER_UNAVAILABLE")),
        (refusal(403, "ORG_NOT_APPROVED"), (403, "ORG_NOT_APPROVED")),
        (refusal(409, "COMMIT_FAILED", txId="tx-1"), (409, "COMMIT_FAILED")),
    ],
)
def test_any_other_failure_is_an_error_and_leaves_the_code_unused(pack, answer, expected):
    pack.instead[REDEEM] = answer
    assert code_of(pack.post()) == expected
    assert pack.rows(Redemption) == [] and pack.state() == ("SOLD", False)
    del pack.instead[REDEEM]
    assert pack.redeem() == "PASSED"


@pytest.mark.parametrize("answer", [stopped, refusal(404, "NOT_FOUND")])
def test_a_second_reading_that_fails_gives_no_result(pack, answer):
    def refused(call):
        pack.instead[UNIT_READ] = answer
        return refusal(409, "ALREADY_REDEEMED")(call)

    pack.instead[REDEEM] = refused
    assert code_of(pack.post()) == (503, "LEDGER_UNAVAILABLE")


# --- The database fails, or has moved on ---


def test_after_the_commit_a_scan_that_cannot_be_stored_changes_nothing(pack, broken_insert):
    broken_insert("PERFORM pg_terminate_backend(pg_backend_pid())")
    assert pack.redeem() == "PASSED" and pack.last["reference"] is None
    assert pack.transactions() == [("COMMITTED", None)]


def test_a_commit_that_cannot_be_recorded_waits(pack, monkeypatch):
    def lost(*args, **kwargs):
        raise OperationalError("UPDATE", {}, psycopg.OperationalError("lost"))

    same = key()
    with monkeypatch.context() as patched:
        patched.setattr(service, "settle", lost)
        assert pack.redeem(headers=same) == "WAITING"
    assert pack.redeem(headers=same) == "PASSED"


@pytest.mark.parametrize("device, result", [(DEVICE, "ALREADY_CHECKED"),
                                            (OTHER_DEVICE, "ALREADY_USED")])  # fmt: skip
def test_a_use_that_is_settled_between_reading_and_locking_sends_nothing(
    pack, monkeypatch, device, result
):
    real = service.submit

    def used_first(session, gateway, actor, **request):
        monkeypatch.setattr(service, "submit", real)
        assert pack.redeem() == "PASSED"
        return real(session, gateway, actor, **request)

    monkeypatch.setattr(service, "submit", used_first)
    # The peer that this request asked was behind.
    assert pack.redeem(device=device) == result
    assert pack.writes() == 1 and len(pack.rows(BlockchainTransaction)) == 1
    assert len(pack.rows(AuditLog)) == 1


def test_no_connection_is_held_while_a_gateway_is_asked(pack):
    held = []
    pack.db.rollback()

    def look(call):
        held.append(get_engine().pool.checkedout())
        return pack.answer(call)

    pack.ledger.answer = look
    refuse_and(pack, "ALREADY_REDEEMED", status="REDEEMED")
    assert pack.redeem() == "ALREADY_USED"
    assert held == [0] * 5


# --- At the same moment ---


@pytest.mark.parametrize("first", [DEVICE, OTHER_DEVICE], ids=["one", "other"])
@pytest.mark.parametrize("settled", [True, False])
def test_two_devices_at_the_same_moment(pack, monkeypatch, first, settled):
    """Both have read "SOLD" before either writes. The second goes on either after the first has
    its answer, or while the first still waits for the ledger."""
    second = OTHER_DEVICE if first == DEVICE else DEVICE
    names = {verification.device_hash(first): "first", verification.device_hash(second): "second"}
    both_read = threading.Barrier(2, timeout=10)
    at_the_ledger, first_done, second_done = (threading.Event() for _ in range(3))
    real_submit = service.submit

    def in_order(session, gateway, actor, **request):
        who = names[threading.current_thread().device]
        both_read.wait()
        if who == "second":
            assert (first_done if settled else at_the_ledger).wait(10)
        return real_submit(session, gateway, actor, **request)

    def contract(call):
        at_the_ledger.set()
        assert settled or second_done.wait(10)
        return pack.contract(call)

    monkeypatch.setattr(service, "submit", in_order)
    # The request runs in a thread of the server, so the device is noted there.
    real_use = redemption.use_code

    def noting(session, gateway, check, device, given_key):
        threading.current_thread().device = verification.device_hash(device)
        return real_use(session, gateway, check, device, given_key)

    monkeypatch.setattr(redemption, "use_code", noting)
    pack.instead[REDEEM] = contract
    label = signed(pack.printed)

    def ask(device, done):
        try:
            return pack.post(device=device, label=label).json()["result"]
        finally:
            done.set()

    pack.db.rollback()
    with ThreadPoolExecutor(2) as pool:
        answers = [pool.submit(ask, first, first_done), pool.submit(ask, second, second_done)]
        results = [answer.result(30) for answer in answers]
    assert results == ["PASSED", "ALREADY_USED" if settled else "WAITING"]
    assert pack.writes() == 1 and len(pack.rows(Redemption)) == 1
    assert pack.transactions() == [("COMMITTED", None)]
    assert pack.redeem(device=first) == "ALREADY_CHECKED"
    assert pack.redeem(device=second) == "ALREADY_USED"


def test_many_at_once_without_any_order(pack):
    devices = [base64.urlsafe_b64encode(bytes([n]) * 32).decode().rstrip("=") for n in range(6)]
    label = signed(pack.printed)
    pack.db.rollback()
    with ThreadPoolExecutor(6) as pool:
        answers = list(pool.map(lambda device: pack.post(device=device, label=label), devices))
    results = sorted(answer.json()["result"] for answer in answers)
    assert results.count("PASSED") == 1
    assert set(results) <= {"PASSED", "WAITING", "ALREADY_USED"}
    assert pack.writes() == 1 and len(pack.rows(Redemption)) == 1


def test_a_double_click_sends_one_write(pack):
    """The same key twice at once: the second finds the first still on its way."""
    same, label = key(), signed(pack.printed)
    second_done = threading.Event()
    at_the_ledger = threading.Event()

    def contract(call):
        at_the_ledger.set()
        assert second_done.wait(10)
        return pack.contract(call)

    pack.instead[REDEEM] = contract
    pack.db.rollback()
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(pack.post, headers=same, label=label)
        assert at_the_ledger.wait(10)
        try:
            assert pack.redeem(headers=same) == "WAITING"
        finally:
            second_done.set()
        assert first.result(30).json()["result"] == "PASSED"
    assert pack.writes() == 1


# --- Unusual activity, a remark beside "passed" ---


def unusual(pack, **more) -> bool:
    assert pack.redeem(**more) == "PASSED"
    return pack.last["unusualActivity"]


def wrong_codes_of_others(pack, ago=1.0) -> None:
    for _ in range(3):
        pack.add(ago, A, "REDEEM", "WRONG", "WRONG_CODE")


def test_a_buyer_who_checked_before_the_sale_was_recorded_is_not_warned(pack):
    """As we advise: have the sale recorded, then check again. The regulator still sees it."""
    pack.unit["status"] = "AT_PHARMACY"
    pack.scan()
    assert pack.redeem() == pack.redeem() == "NO_SALE"
    pack.unit["status"] = "SOLD"
    pack.scan()
    assert unusual(pack) is False
    assert "R2" in {row.rule_code for row in pack.rows(SuspiciousActivity)}


def test_the_buyers_own_wrong_codes_do_not_warn(pack):
    for _ in range(4):
        pack.redeem(WRONG)
    assert unusual(pack) is False


@pytest.mark.parametrize("count, expected", [(2, False), (3, True)])
def test_wrong_codes_of_other_devices_warn(pack, count, expected):
    for _ in range(count):
        assert pack.redeem(WRONG, device=OTHER_DEVICE) == "WRONG_CODE"
    pack.redeem(WRONG)  # the buyer's own is not the third
    assert unusual(pack) is expected


def test_wrong_codes_count_for_24_hours_before_the_use(pack):
    wrong_codes_of_others(pack, ago=24 * 60 + 1)
    assert unusual(pack) is False


def test_the_right_code_from_another_device_before_the_sale_warns(pack):
    pack.unit["status"] = "AT_PHARMACY"
    assert pack.redeem(device=OTHER_DEVICE) == "NO_SALE"
    pack.unit["status"] = "SOLD"
    assert unusual(pack) is True


@pytest.mark.parametrize("others, expected", [([A, B], False), ([A, B, C], True)])
def test_the_buyers_own_device_counts_as_one_of_four(pack, others, expected):
    for device in others:
        pack.add(5, device)
    pack.scan()
    assert unusual(pack) is expected


@pytest.mark.parametrize(
    "decisions, expected",
    [
        (["SUSPECTED_COPY"], True),
        (["NO_COPY_FOUND"], False),
        (["INCONCLUSIVE"], False),
        (["SUSPECTED_COPY", "NO_COPY_FOUND"], False),
        (["NO_COPY_FOUND", "SUSPECTED_COPY"], True),
    ],
)
def test_the_last_closed_case_decides_and_settles_the_earlier_checks(pack, decisions, expected):
    wrong_codes_of_others(pack)
    for decision in decisions:
        pack.close_case(decision=decision)
    assert unusual(pack) is expected


def test_checks_after_the_case_count_again(pack):
    pack.close_case(func.now() - timedelta(minutes=5))
    wrong_codes_of_others(pack)
    assert unusual(pack) is True


def test_an_open_case_and_one_of_another_pack_say_nothing(pack):
    pack.db.rollback()
    first = pack.db.get_one(MedicineUnit, pack.unit_id)
    other = MedicineUnit(
        id=uuid.uuid4(), unit_code="ANOTHER", batch_id=first.batch_id, group_id=first.group_id,
        data_hash="0" * 64, owner_id_cache=first.owner_id_cache, status_cache="SOLD",
    )  # fmt: skip
    person = pack.db.scalar(select(User.id).limit(1))
    pack.db.add(other)
    pack.db.flush()
    pack.db.add(Investigation(unit_id=pack.unit_id, opened_by=person, status="OPEN"))
    pack.db.add(
        Investigation(
            unit_id=other.id, opened_by=person, status="CLOSED", decision="SUSPECTED_COPY",
            notes="n", closed_by=person, closed_at=func.now(),
        )
    )  # fmt: skip
    pack.db.commit()
    assert unusual(pack) is False


@pytest.mark.parametrize("before", [False, True])
def test_the_same_key_gives_the_same_remark_whatever_came_later(pack, before):
    if before:
        wrong_codes_of_others(pack)
    same = key()
    assert unusual(pack, headers=same) is before
    # More later checks than are read of one pack, each by another device, and before a sale.
    pack.db.rollback()
    pack.db.execute(
        text("""
            INSERT INTO scan_records
                (unit_id, submitted_code, device_hash, stage, code_result, result, reference)
            SELECT :unit_id, 'U', lpad(to_hex(n), 64, '0'), 'REDEEM', 'RIGHT', 'NO_SALE',
                   lpad(to_hex(n), 8, '0')
            FROM generate_series(1, 600) AS n"""),
        {"unit_id": pack.unit_id},
    )
    pack.db.commit()
    pack.close_case(decision="NO_COPY_FOUND" if before else "SUSPECTED_COPY")
    assert unusual(pack, headers=same) is before


def test_after_a_lost_answer_the_remark_comes_with_the_pass(pack):
    wrong_codes_of_others(pack)
    same = key()
    pack.lose_the_answer(sent=True)
    assert pack.redeem(headers=same) == "WAITING"  # which says nothing of it: see redeem()
    assert unusual(pack, headers=same) is True


def test_the_remark_is_there_if_the_first_request_ends_just_before_the_second(pack, monkeypatch):
    """The second one read the records too early, and submit() repeats the outcome."""
    wrong_codes_of_others(pack)
    real, same = service.submit, key()

    def used_first(session, gateway, actor, **request):
        monkeypatch.setattr(service, "submit", real)
        assert unusual(pack, headers=same) is True
        return real(session, gateway, actor, **request)

    monkeypatch.setattr(service, "submit", used_first)
    assert unusual(pack, headers=same) is True
    assert pack.writes() == 1


def test_no_other_answer_tells_of_it(pack):
    """redeem() looks at each one."""
    wrong_codes_of_others(pack)
    pack.close_case(decision="SUSPECTED_COPY")
    assert pack.scan().json()["unusualActivity"] is False
    pack.unit["status"] = "AT_PHARMACY"
    assert [pack.redeem(WRONG), pack.redeem()] == ["WRONG_CODE", "NO_SALE"]
    pack.unit["status"] = "SOLD"
    assert unusual(pack) is True
    assert pack.redeem() == "ALREADY_CHECKED"
    assert pack.redeem(device=OTHER_DEVICE) == "ALREADY_USED"
    pack.unit["recallStatus"] = "RECALLED"
    assert pack.redeem() == "RECALLED"


def raising(session, *args):
    raise KeyError(UNIT)


def running(statement):
    return lambda session, *args: session.execute(text(statement))


FAULTS = [
    (raising, "KeyError (no SQLSTATE)"),
    (running("SELECT 1 / 0"), "(22012)"),
    (running("SELECT pg_sleep(20)"), "(57014)"),
]


@pytest.mark.parametrize("fault, ending", FAULTS)
def test_a_remark_that_fails_changes_nothing_else(pack, monkeypatch, caplog, fault, ending):
    wrong_codes_of_others(pack)
    monkeypatch.setattr(alerts, "moment_of_use", fault)
    same = key()
    for _ in range(2):
        caplog.clear()
        assert unusual(pack, headers=same) is False
        assert pack.last["reference"] == pack.scans()[-1].reference
        (line,) = [each for each in caplog.records if each.levelno >= logging.ERROR]
        assert line.getMessage().startswith("unusual activity was not looked for: ")
        assert line.getMessage().endswith(ending) and line.exc_info is None
        for secret in (UNIT, str(pack.unit_id), DEVICE):
            assert secret not in caplog.text
    assert pack.transactions() == [("COMMITTED", None)] and pack.writes() == 1
    assert len(pack.rows(Redemption)) == len(pack.rows(AuditLog)) == 1
    assert pack.state() == ("REDEEMED", False)
    assert get_engine().pool.checkedout() == 0


def test_a_connection_lost_before_the_code_is_sent_uses_nothing_up(pack, monkeypatch):
    """As at any other statement there. Above all, nothing is sent without its record."""
    with monkeypatch.context() as broken:
        broken.setattr(
            alerts, "moment_of_use", running("SELECT pg_terminate_backend(pg_backend_pid())")
        )
        with pytest.raises(SQLAlchemyError):
            pack.post()
    assert pack.writes() == 0 and pack.state() == ("SOLD", False)
    assert pack.rows(Redemption) == pack.rows(AuditLog) == pack.transactions() == []
    assert unusual(pack) is False


def test_a_connection_lost_when_the_key_asks_again_costs_only_the_remark(pack, monkeypatch):
    wrong_codes_of_others(pack)
    same = key()
    assert unusual(pack, headers=same) is True
    with monkeypatch.context() as broken:
        broken.setattr(
            alerts, "moment_of_use", running("SELECT pg_terminate_backend(pg_backend_pid())")
        )
        assert unusual(pack, headers=same) is False and pack.last["reference"]
    assert unusual(pack, headers=same) is True


def test_a_rollback_that_fails_after_the_remark_costs_nothing(pack, monkeypatch):
    real, same = alerts.unusual_activity, key()
    pack.redeem(headers=same)

    def lost(session):
        monkeypatch.setattr(Session, "rollback", real_rollback)
        raise OperationalError("ROLLBACK", {}, psycopg.OperationalError("lost"))

    def then_lost(session, *args):
        found = real(session, *args)
        monkeypatch.setattr(Session, "rollback", lost)
        return found

    real_rollback = Session.rollback
    monkeypatch.setattr(alerts, "unusual_activity", then_lost)
    assert unusual(pack, headers=same) is False and pack.last["reference"]
    assert Session.rollback is real_rollback  # so it did fail


def test_the_remark_is_told_with_a_pass_only():
    check = verification.LabelCheck("READY", unusual_activity=True)
    said = {
        result: verification.told(check, result, None).unusual_activity
        for result in get_args(CheckResult)
    }
    assert [result for result, unusual in said.items() if unusual] == ["PASSED"]


@pytest.mark.parametrize("timed_out", [False, True])
def test_the_time_limit_ends_with_the_remark(pack, monkeypatch, caplog, timed_out):
    limits, real = [], alerts.unusual_activity

    def noting(session, *args):
        found = real(session, *args)
        limits.append(session.scalar(select(func.current_setting("statement_timeout"))))
        return found

    monkeypatch.setattr(alerts, "unusual_activity", noting)
    if timed_out:
        monkeypatch.setattr(alerts, "moment_of_use", running("SELECT pg_sleep(20)"))
    same = key()
    assert unusual(pack, headers=same) is unusual(pack, headers=same) is False
    assert limits == ["0", "0"]
    assert caplog.text.count("(57014)") == (2 if timed_out else 0)


# --- Secrets ---


def everything_stored(db) -> str:
    db.rollback()
    names = db.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).all()
    return "\n".join(
        str(row) for name in names for row in db.scalars(text(f"SELECT t::text FROM {name} t"))
    )


def test_the_code_and_the_device_secret_are_kept_nowhere(pack, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    answers = [pack.post(WRONG), pack.post(WRONG + "X"), pack.post(headers={"X": "no key"})]
    pack.instead[REDEEM] = stopped
    answers.append(pack.post())
    pack.lose_the_answer(sent=True)
    answers += [pack.post(), pack.post(), pack.post(device=OTHER_DEVICE)]
    stored = everything_stored(pack.db)
    assert UNIT in stored and "ALREADY_USED" in stored
    printed = caplog.text + "".join(capfd.readouterr())
    assert "gateway of RegulatorMSP" in printed and UNIT not in printed
    sent = "\n".join(call.sent for call in pack.ledger.calls)
    told = "\n".join(answer.text for answer in answers)
    secrets = [RIGHT, RIGHT.replace("-", ""), WRONG, WRONG.replace("-", ""), DEVICE, OTHER_DEVICE]
    for place in (stored, printed, sent, told):
        for secret in secrets:
            assert secret.lower() not in place.lower()


def test_the_fingerprint_of_the_request_does_not_depend_on_the_code_or_the_device(pack):
    """Ten characters can be tried out against a plain hash."""
    pack.redeem()
    (row,) = pack.rows(BlockchainTransaction)
    known = json.dumps(["RedeemUnit", {"unitCode": UNIT}], separators=(",", ":"))
    assert row.request_hash == hashlib.sha256(known.encode()).hexdigest()


def test_a_printed_request_shows_no_secret():
    asked = RedeemRequest(label="a label", device=DEVICE, code=RIGHT)
    assert DEVICE not in repr(asked) and RIGHT not in repr(asked) and "a label" not in repr(asked)
