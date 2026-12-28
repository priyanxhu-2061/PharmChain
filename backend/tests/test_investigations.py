"""Cases: opening and closing one, and what happens when two people or a check come at once."""

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import partial

import psycopg
import pytest
from conftest import make_user
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from test_alerts import quiet_model as quiet_model  # a fixture
from test_alerts_api import ALERTS, CASES, CLERK, WatchedPack
from test_redeem import A, B
from test_verify import UNIT, code_of

from app.core.db import get_engine
from app.models import (
    AuditLog,
    Investigation,
    MedicineUnit,
    ScanRecord,
    SuspiciousActivity,
    User,
)
from app.services import alerts

NOTES = "The pharmacy scanned it twice."
TOO_LONG = "this took too long; nothing was changed"
CLOSING = {"decision": "NO_COPY_FOUND", "notes": NOTES}


class CasePack(WatchedPack):
    def open(self, unit_code=UNIT):
        return self.regulator.post(CASES, json={"unitCode": unit_code})

    def opened(self) -> str:
        """The ID of a new case."""
        response = self.open()
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def close(self, case_id, **changes):
        return self.regulator.post(f"{CASES}/{case_id}/close", json=CLOSING | changes)

    def second_use(self, ago=0.0) -> None:
        """A check that raises R1, not judged yet."""
        self.add(ago, B, "REDEEM", "RIGHT", "ALREADY_USED")

    def case(self) -> Investigation:
        (case,) = self.rows(Investigation)
        return case

    def audit(self) -> list[tuple]:
        return [
            (row.action, row.entity_type, row.entity_id, row.user_id)
            for row in sorted(self.rows(AuditLog), key=lambda row: row.id)
        ]

    def clerk(self) -> uuid.UUID:
        self.db.rollback()
        return self.db.scalar(select(User.id).where(User.email == CLERK))


@pytest.fixture
def pack(live):
    return CasePack(live)


def both(*actions) -> list:
    """All at the same moment."""
    start = threading.Barrier(len(actions), timeout=10)

    def run(action):
        start.wait()
        return action()

    with ThreadPoolExecutor(len(actions)) as threads:
        return [each.result(20) for each in [threads.submit(run, action) for action in actions]]


# --- Opening ---


def test_a_case_is_opened_also_without_an_alert(pack):
    response = pack.open()
    assert response.status_code == 201
    case = pack.case()
    assert response.json() == {
        "id": str(case.id),
        "unitCode": UNIT,
        "brandName": "Calmol",
        "batchNo": "B-1",
        "status": "OPEN",
        "openedBy": CLERK,
        "openedAt": response.json()["openedAt"],
        "decision": None,
        "notes": None,
        "closedBy": None,
        "closedAt": None,
    }
    assert pack.audit() == [("case.open", "investigation", str(case.id), pack.clerk())]
    assert pack.get(CASES) == pack.seen()["cases"] == [response.json()]


def test_an_unknown_pack_has_no_case(pack):
    assert code_of(pack.open("NOBODY")) == (404, "NOT_FOUND")
    assert pack.rows(Investigation) == pack.audit() == []


def test_a_pack_that_the_ledger_may_still_refuse_has_no_case(pack):
    pack.change(MedicineUnit, synced_at=None)
    assert code_of(pack.open()) == (409, "UNIT_NOT_READY")
    assert pack.rows(Investigation) == pack.audit() == []


@pytest.mark.parametrize("body", [{}, {"unitCode": " "}, {"unitCode": UNIT, "status": "CLOSED"}])
def test_a_wrong_request_opens_nothing(pack, body):
    assert code_of(pack.regulator.post(CASES, json=body)) == (400, "INVALID_INPUT")
    assert pack.rows(Investigation) == []


def test_a_pack_has_one_open_case(pack):
    first = pack.opened()
    assert code_of(pack.open()) == (409, "CASE_OPEN")
    assert len(pack.audit()) == 1
    pack.more("ANOTHER")
    assert pack.open("ANOTHER").status_code == 201
    assert pack.close(first).status_code == 200
    second = pack.opened()
    assert [each["id"] for each in pack.seen()["cases"]] == [second, first]


def test_two_who_open_at_once_get_one_case(pack):
    other = pack.signed_in(CLERK)
    answers = both(pack.open, partial(other.post, CASES, json={"unitCode": UNIT}))
    assert sorted(code_of(each) for each in answers) == [(201, None), (409, "CASE_OPEN")]
    assert pack.case().status == "OPEN" and len(pack.audit()) == 1


# --- The list ---


def test_cases_are_listed_newest_first_and_by_status(pack):
    pack.more("SECOND", "THIRD")
    first = pack.opened()
    pack.close(first)
    second, third = (pack.open(code).json()["id"] for code in ("SECOND", "THIRD"))

    def ids(query=""):
        return [each["id"] for each in pack.get(CASES + query)]

    assert ids() == [third, second, first]
    assert ids("?status=OPEN") == [third, second]
    assert ids("?status=CLOSED") == [first]
    assert ids("?limit=1&offset=1") == [second]
    assert code_of(pack.regulator.get(f"{CASES}?status=open")) == (400, "INVALID_INPUT")


# --- Closing ---


@pytest.mark.parametrize("decision", ["NO_COPY_FOUND", "SUSPECTED_COPY", "INCONCLUSIVE"])
def test_closing_settles_the_open_alerts_of_this_pack(pack, decision, caplog):
    other = pack.more("ANOTHER")["ANOTHER"]
    pack.alert(other)
    pack.second_use(1)
    pack.judge()
    case_id = pack.opened()
    response = pack.close(case_id, decision=decision)
    assert response.status_code == 200
    answer = response.json()
    assert (answer["status"], answer["decision"], answer["notes"]) == ("CLOSED", decision, NOTES)
    assert (answer["openedBy"], answer["closedBy"]) == (CLERK, CLERK)
    assert answer["closedAt"] > answer["openedAt"]
    settled = {row.unit_id: row.investigation_id for row in pack.rows(SuspiciousActivity)}
    assert settled == {pack.unit_id: uuid.UUID(case_id), other: None}
    seen = pack.seen()
    assert seen["openAlerts"] == [] and seen["cases"] == [answer]
    assert [each["caseId"] for each in seen["settledAlerts"]] == [case_id]
    assert [each["unitCode"] for each in pack.get(ALERTS)] == ["ANOTHER"]
    assert pack.audit()[1:] == [("case.close", "investigation", case_id, pack.clerk())]
    assert NOTES not in caplog.text


def test_the_person_who_closes_may_be_another(pack):
    case_id = pack.opened()
    make_user(pack.db, "second@regulator.medishield.example", "RegulatorMSP", "REGULATOR")
    second = pack.signed_in("second@regulator.medishield.example")
    answer = second.post(f"{CASES}/{case_id}/close", json=CLOSING).json()
    assert answer["openedBy"] == CLERK
    assert answer["closedBy"] == "second@regulator.medishield.example"


def test_an_unknown_case_is_not_found(pack):
    assert code_of(pack.close(uuid.uuid4())) == (404, "NOT_FOUND")
    assert code_of(pack.close("no")) == (400, "INVALID_INPUT")


@pytest.mark.parametrize(
    "changes",
    [
        {"notes": ""},
        {"notes": " \n "},
        {"notes": "x" * 2001},
        {"notes": "a\x00b"},
        {"notes": "\u200d"},
        {"notes": None},
        {"decision": "COPY"},
        {"decision": None},
        {"closedBy": CLERK},
    ],
)
def test_a_wrong_decision_closes_nothing(pack, changes):
    case_id = pack.opened()
    assert code_of(pack.close(case_id, **changes)) == (400, "INVALID_INPUT")
    assert pack.case().status == "OPEN" and len(pack.audit()) == 1


@pytest.mark.parametrize(
    "typed, kept",
    [
        ("  <b>two</b>\r\nlines — नेपाल ", "<b>two</b>\nlines — नेपाल"),
        (" " + "x" * 2000 + "\n", "x" * 2000),
        ("x", "x"),
    ],
)
def test_notes_are_kept_as_typed_and_trimmed(pack, typed, kept):
    case_id = pack.opened()
    assert pack.close(case_id, notes=typed).json()["notes"] == kept
    assert pack.case().notes == kept


def test_a_closed_case_stays_as_it_is(pack):
    case_id = pack.opened()
    pack.close(case_id)
    pack.second_use()
    pack.judge()
    again = pack.close(case_id, decision="SUSPECTED_COPY", notes="another")
    assert code_of(again) == (409, "CASE_CLOSED")
    case = pack.case()
    assert (case.decision, case.notes) == ("NO_COPY_FOUND", NOTES)
    assert set(pack.alerts()) == {"R1"} and len(pack.audit()) == 2


def test_two_who_close_at_once_leave_one_decision(pack):
    pack.second_use(1)
    pack.judge()
    case_id = pack.opened()
    other = pack.signed_in(CLERK)
    changes = {"decision": "SUSPECTED_COPY", "notes": "the other"}
    answers = both(
        partial(pack.close, case_id),
        partial(other.post, f"{CASES}/{case_id}/close", json=changes),
    )
    assert sorted(code_of(each) for each in answers) == [(200, None), (409, "CASE_CLOSED")]
    (won,) = [each.json() for each in answers if each.status_code == 200]
    case = pack.case()
    assert (case.decision, case.notes) == (won["decision"], won["notes"])
    assert len(pack.audit()) == 2


# --- Checks around the closing ---


def test_a_check_that_was_not_judged_yet_is_settled_too(pack):
    case_id = pack.opened()
    pack.second_use()
    assert pack.close(case_id).status_code == 200
    (alert,) = pack.rows(SuspiciousActivity)
    assert (alert.rule_code, alert.investigation_id) == ("R1", uuid.UUID(case_id))
    pack.judge()
    assert pack.alerts() == {}


@pytest.mark.parametrize("moment", ["before", "after"])
def test_a_check_stored_while_the_case_is_closed_is_not_lost(pack, engine, monkeypatch, moment):
    """Before or after the closing has read the checks. It counts once: here or later."""
    pack.second_use(1)
    pack.judge()
    case_id = pack.opened()
    real, thread = alerts.judge_pack, ThreadPoolExecutor(1)
    later = []

    def check_comes_in():
        pack.second_use()

        def judge():
            with Session(engine) as session:
                alerts.after_check(session, pack.unit_id)

        later.append(thread.submit(judge))

    def judging(session, unit_id, *args, **more):
        monkeypatch.setattr(alerts, "judge_pack", real)
        if moment == "before":
            check_comes_in()
        real(session, unit_id, *args, **more)
        if moment == "after":
            check_comes_in()

    monkeypatch.setattr(alerts, "judge_pack", judging)
    assert pack.close(case_id).status_code == 200
    later[0].result(10)
    thread.shutdown()
    pack.judge()
    settled = [row for row in pack.rows(SuspiciousActivity) if row.investigation_id]
    assert [row.evidence for row in settled] == [{"already_used": 1}]
    assert pack.alerts()["R1"].evidence == {"already_used": 1}


def test_a_check_judged_while_the_closing_waits_is_settled_once(pack, engine, monkeypatch):
    """The end of the case is a time after the lock. The start of the transaction would be older
    than this check, which the case settles, and the check would raise the same alert again."""
    # Long enough for a slow computer. What is tested is the order.
    for limit in ("LOCK_MS", "STATEMENT_MS", "TRANSACTION_MS"):
        monkeypatch.setattr(alerts, limit, 20_000)
    case_id = pack.opened()
    waiting = text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted")
    with ThreadPoolExecutor(1) as thread, Session(engine) as holder:
        alerts.lock_pack(holder, pack.unit_id)
        closing = thread.submit(pack.close, case_id)
        give_up = time.monotonic() + 10
        while holder.scalar(waiting) == 0:
            assert time.monotonic() < give_up, "the closing never waited"
            time.sleep(0.01)
        holder.add(
            ScanRecord(
                unit_id=pack.unit_id, submitted_code=UNIT, device_hash=B, stage="REDEEM",
                code_result="RIGHT", result="ALREADY_USED", reference="WXYZ2345",
                scanned_at=func.clock_timestamp(),
            )
        )  # fmt: skip
        holder.flush()
        alerts.judge_pack(holder, pack.unit_id)
        holder.commit()
        assert closing.result(15).status_code == 200
    # Whatever is checked next judges the old checks too.
    pack.judge()
    assert pack.alerts() == {}
    (alert,) = pack.rows(SuspiciousActivity)
    assert (alert.rule_code, alert.investigation_id) == ("R1", uuid.UUID(case_id))


def test_a_second_case_leaves_the_alerts_of_the_first(pack):
    pack.second_use(1)
    pack.judge()
    first = pack.opened()
    pack.close(first)
    pack.second_use()
    pack.judge()
    second = pack.opened()
    assert pack.close(second, decision="INCONCLUSIVE").status_code == 200
    settled = pack.seen()["settledAlerts"]
    # The alerts of the last case first.
    assert [(each["rule"], each["caseId"]) for each in settled] == [("R1", second), ("R1", first)]


# --- When it fails ---


@pytest.mark.parametrize("place", ["load_pack", "judge", "raise_alerts"])
def test_a_judgement_that_fails_leaves_the_case_open(pack, monkeypatch, place):
    pack.second_use()
    case_id = pack.opened()

    def fault(*args, **more):
        raise KeyError(UNIT)

    with monkeypatch.context() as broken:
        broken.setattr(alerts, place, fault)
        with pytest.raises(KeyError):
            pack.close(case_id)
    assert pack.case().status == "OPEN" and pack.rows(SuspiciousActivity) == []
    assert len(pack.audit()) == 1 and get_engine().pool.checkedout() == 0
    assert pack.close(case_id).status_code == 200


def test_a_lost_database_leaves_the_case_open(pack, monkeypatch):
    case_id = pack.opened()

    def lost(*args, **more):
        raise OperationalError("SELECT", {}, psycopg.OperationalError("lost"))

    with monkeypatch.context() as broken:
        broken.setattr(alerts, "judge_pack", lost)
        assert code_of(pack.close(case_id)) == (503, "DATABASE_UNAVAILABLE")
    assert pack.case().status == "OPEN"


def test_a_pack_that_is_busy_is_not_waited_for_long(pack, engine, monkeypatch):
    monkeypatch.setattr(alerts, "LOCK_MS", 100)
    case_id = pack.opened()
    with Session(engine) as other:
        alerts.lock_pack(other, pack.unit_id)
        answer = pack.close(case_id)
    assert code_of(answer) == (409, "CONFLICT") and answer.json()["message"] == TOO_LONG
    assert pack.case().status == "OPEN" and len(pack.audit()) == 1
    assert pack.close(case_id).status_code == 200


def test_a_slow_judgement_is_stopped(pack, monkeypatch):
    monkeypatch.setattr(alerts, "STATEMENT_MS", 100)
    case_id = pack.opened()
    with monkeypatch.context() as slow:
        slow.setattr(
            alerts, "judge_pack", lambda session, *_, **__: session.execute(func.pg_sleep(5))
        )
        answer = pack.close(case_id)
    assert code_of(answer) == (409, "CONFLICT") and answer.json()["message"] == TOO_LONG
    assert pack.case().status == "OPEN"


def test_a_closing_that_takes_too_long_in_all_leaves_the_case_open(pack, monkeypatch):
    """No single statement is too slow here. PostgreSQL then ends the connection."""
    pack.second_use()
    case_id = pack.opened()

    def slow(session, *_, **__):
        for _ in range(50):
            session.execute(func.pg_sleep(0.1))

    with monkeypatch.context() as slowed:
        # Only here: the closing at the end must succeed, also on a slow computer.
        slowed.setattr(alerts, "TRANSACTION_MS", 300)
        slowed.setattr(alerts, "judge_pack", slow)
        assert code_of(pack.close(case_id)) == (503, "DATABASE_UNAVAILABLE")
    assert pack.case().status == "OPEN" and len(pack.audit()) == 1
    assert pack.rows(SuspiciousActivity) == []
    assert pack.close(case_id).status_code == 200


def test_the_time_limits_end_with_the_closing(pack):
    pack.close(pack.opened())
    with Session(get_engine()) as session:
        for name in ("lock_timeout", "statement_timeout", "transaction_timeout"):
            assert session.scalar(select(func.current_setting(name))) == "0"


def test_the_decision_counts_for_the_buyer(pack):
    """What Task 4 looks for is what a closing stores."""
    pack.close(pack.opened(), decision="SUSPECTED_COPY")
    assert pack.redeem() == "PASSED" and pack.last["unusualActivity"] is True
    assert A not in str(pack.seen())
