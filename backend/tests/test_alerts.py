"""Alerts after a buyer's check. The rules have their own tests (test_rules.py): here is what is
read, what is stored, and that nothing of it changes the answer to the buyer."""

import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from copy import copy
from datetime import timedelta

import psycopg
import pytest
from conftest import FakeLedger, refusal, statements_run
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from test_migrate import role_engine as role_engine  # a fixture
from test_redeem import OTHER_DEVICE, WRONG, SoldPack
from test_verify import DEVICE, UNIT, UNIT_READ, code_of

from app.core.db import get_engine
from app.detection import features, forest
from app.main import create_app
from app.models import (
    BlockchainTransaction,
    Investigation,
    MedicineUnit,
    Redemption,
    Sale,
    ScanRecord,
    SuspiciousActivity,
    User,
)
from app.services import alerts, verification
from app.services import ledger as service
from app.services.effects import RECORD_SALE, REDEEM, REGISTER_UNITS

A, B, C, D = (letter * 64 for letter in "abcd")
MODEL = forest.load(forest.MODEL)


class JudgedPack(SoldPack):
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

    def add_many(self, count: int) -> None:
        """Old checks, one each minute, the newest a day ago."""
        self.db.rollback()
        self.db.execute(
            text("""
                INSERT INTO scan_records
                    (unit_id, submitted_code, device_hash, stage, code_result, result, reference,
                     scanned_at)
                SELECT :unit_id, 'U', repeat('a', 64), 'SCAN', 'NONE', 'READY',
                       lpad(to_hex(n), 8, '0'), now() - interval '1 day' - n * interval '1 minute'
                FROM generate_series(1, :count) AS n"""),
            {"unit_id": self.unit_id, "count": count},
        )
        self.db.commit()
        # As autovacuum does in time.
        self.db.execute(text("ANALYZE scan_records"))
        self.db.commit()

    def another(self) -> "JudgedPack":
        """A second pack of the same group."""
        self.db.rollback()
        first = self.db.get_one(MedicineUnit, self.unit_id)
        unit = MedicineUnit(
            id=uuid.uuid4(), unit_code="ANOTHER", batch_id=first.batch_id, group_id=first.group_id,
            data_hash="0" * 64, owner_id_cache=first.owner_id_cache, status_cache="SOLD",
        )  # fmt: skip
        self.db.add(unit)
        self.db.flush()
        other = copy(self)
        other.unit_id = unit.id
        self.db.commit()
        return other

    def judge(self) -> None:
        alerts.after_check(self.db, self.unit_id)
        assert not self.db.in_transaction()

    def alerts(self) -> dict[str, SuspiciousActivity]:
        """The open ones, by rule."""
        rows = [
            row
            for row in self.rows(SuspiciousActivity)
            if row.unit_id == self.unit_id and row.investigation_id is None
        ]
        found = {row.rule_code: row for row in rows}
        assert len(found) == len(rows)
        return found

    def close_case(self, closed_at=None) -> uuid.UUID:
        """As Task 5 will: the open alerts go to the case."""
        self.db.rollback()
        person = self.db.scalar(select(User.id).limit(1))
        case = Investigation(
            unit_id=self.unit_id, opened_by=person, status="CLOSED", decision="NO_COPY_FOUND",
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

    def record(self, function_name: str, status: str) -> uuid.UUID:
        """A sale or a use, whose ledger write has this status."""
        self.db.rollback()
        row = BlockchainTransaction(
            function_name=function_name, entity_type="medicine_unit", entity_id=UNIT,
            idempotency_key=uuid.uuid4(), request_hash="0" * 64, status=status,
        )  # fmt: skip
        self.db.add(row)
        self.db.flush()
        seller = self.db.scalars(select(User).limit(1)).one()
        if function_name == RECORD_SALE:
            self.db.add(Sale(id=row.id, unit_id=self.unit_id, sold_by=seller.id,
                             pharmacy_id=seller.organisation_id))  # fmt: skip
        else:
            self.db.add(Redemption(id=row.id, unit_id=self.unit_id, device_hash=A))
        self.db.commit()
        return row.id


@pytest.fixture
def pack(live):
    return JudgedPack(live)


@pytest.fixture(autouse=True)
def quiet_model(monkeypatch):
    """The stored model, with a limit that no pack is above, unless a test sets one."""
    use_limit(monkeypatch, 0.999)


def use_limit(monkeypatch, limit: float) -> None:
    changed = forest.Forest(MODEL.trees, MODEL.samples, limit, MODEL.version)
    monkeypatch.setattr(alerts, "model", lambda: changed)


# --- What is read ---


def test_the_checks_are_read_in_order_of_time(pack):
    pack.add(5, B, "REDEEM", "WRONG", "WRONG_CODE")
    pack.add(9, None)
    pack.add(1, A, "REDEEM", "RIGHT", "NO_SALE")
    read = alerts.load_pack(pack.db, pack.unit_id)
    seen = [(each.device, each.stage, each.code_result, each.result) for each in read.checks]
    assert seen == [
        ("", "SCAN", "NONE", "READY"),
        (B, "REDEEM", "WRONG", "WRONG_CODE"),
        (A, "REDEEM", "RIGHT", "NO_SALE"),
    ]
    times = [each.at for each in read.checks]
    assert times == sorted(times) and times[0].tzinfo is not None
    assert (read.sale_at, read.used_at, read.used_by) == (None, None, None)


def test_only_the_newest_500_checks_of_this_pack_are_read(pack):
    pack.add_many(600)
    pack.add(0, B)
    pack.db.add(ScanRecord(submitted_code="X", stage="SCAN", code_result="NONE",
                           result="NOT_REGISTERED", reference="ABCD2345"))  # fmt: skip
    pack.db.commit()
    checks = alerts.load_pack(pack.db, pack.unit_id).checks
    assert len(checks) == 500
    assert [each.device for each in checks] == [A] * 499 + [B]


@pytest.mark.parametrize("status", ["PENDING", "FAILED", "COMMITTED"])
def test_a_sale_and_a_use_count_once_the_ledger_has_them(pack, status):
    pack.record(RECORD_SALE, status)
    pack.record(REDEEM, status)
    read = alerts.load_pack(pack.db, pack.unit_id)
    if status == "COMMITTED":
        (sale,), (use,) = pack.rows(Sale), pack.rows(Redemption)
        assert (read.sale_at, read.used_at, read.used_by) == (sale.sold_at, use.redeemed_at, A)
    else:
        assert (read.sale_at, read.used_at, read.used_by) == (None, None, None)


def test_the_work_does_not_grow_with_the_number_of_old_checks(pack):
    """Counted, not timed, so that a slow computer changes nothing."""
    pack.add_many(500)
    statements = statements_run(pack.db, pack.judge)
    pack.db.execute(text("DELETE FROM scan_records"))
    pack.db.commit()
    pack.add_many(5000)
    assert statements_run(pack.db, pack.judge) == statements
    query = alerts.newest_checks(pack.unit_id).compile(
        dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
    )
    explain = f"EXPLAIN (ANALYZE, FORMAT JSON) {query}"
    part = pack.db.connection().exec_driver_sql(explain).scalar_one()[0]["Plan"]
    while "Plans" in part:
        (part,) = part["Plans"]
    assert part["Index Name"] == "ix_scan_records_unit_id_scanned_at"
    # One or two more, to see that no other check has the same time as the last one.
    assert part["Actual Rows"] <= 502


# --- What is raised ---

RAISED = {
    "R1": ("HIGH", {"already_used": 1}, [(0, B, "REDEEM", "RIGHT", "ALREADY_USED")]),
    "R2": ("HIGH", {"no_sale": 1}, [(0, A, "REDEEM", "RIGHT", "NO_SALE")]),
    "R3": (
        "MEDIUM",
        {"wrong_codes": 3, "hours": 24},
        [(ago, A, "REDEEM", "WRONG", "WRONG_CODE") for ago in (2, 1, 0)],
    ),
    "R4": ("MEDIUM", {"devices": 4}, [(ago, one) for ago, one in enumerate((A, B, C, D))]),
    "R5": ("LOW", {"scans": 6, "minutes": 10}, [(ago,) for ago in range(6)]),
    "R6": ("LOW", {"scans_after_use": 1}, [(-1, B)]),
    "R7": (
        "HIGH",
        {"record_mismatches": 1},
        [(0, A, "SCAN", "NONE", "RECORD_MISMATCH")],
    ),
}


@pytest.mark.parametrize("rule", RAISED)
def test_each_rule_raises_one_alert(pack, rule):
    severity, evidence, checks = RAISED[rule]
    if rule == "R6":
        pack.record(REDEEM, "COMMITTED")
    for check in checks:
        pack.add(*check)
    pack.judge()
    (alert,) = pack.alerts().values()
    assert (alert.rule_code, alert.severity, alert.evidence) == (rule, severity, evidence)
    assert (alert.unit_id, alert.times) == (pack.unit_id, 1)
    newest = max(scan.scanned_at for scan in pack.scans())
    assert alert.created_at == alert.last_seen_at == newest


def test_a_pack_that_nothing_is_wrong_with_has_no_alert(pack):
    pack.add()
    pack.judge()
    assert pack.rows(SuspiciousActivity) == []


def test_an_alert_changes_only_when_its_evidence_does(pack):
    pack.add(8, B, "REDEEM", "RIGHT", "ALREADY_USED")
    pack.judge()
    first = pack.alerts()["R1"]
    kept = (first.id, first.created_at)
    # A harmless check: R1 still applies, with the same evidence.
    pack.add(6)
    pack.judge()
    same = pack.alerts()["R1"]
    assert (same.id, same.created_at, same.last_seen_at, same.times) == (*kept, kept[1], 1)
    pack.add(4, B, "REDEEM", "RIGHT", "ALREADY_USED")
    pack.judge()
    again = pack.alerts()["R1"]
    assert (again.id, again.created_at, again.times) == (*kept, 2)
    assert again.evidence == {"already_used": 2}
    assert again.last_seen_at == pack.scans()[-1].scanned_at > kept[1]


def test_an_alert_that_no_longer_applies_stays(pack):
    for ago in (1503, 1502, 1501):
        pack.add(ago, A, "REDEEM", "WRONG", "WRONG_CODE")
    pack.judge()
    pack.add()
    pack.judge()
    alert = pack.alerts()["R3"]
    assert alert.times == 1 and alert.last_seen_at < pack.scans()[-1].scanned_at


def test_two_checks_at_the_same_moment_give_one_alert(pack, engine):
    pack.add(1, B, "REDEEM", "RIGHT", "ALREADY_USED")
    pack.add(0, B, "REDEEM", "RIGHT", "ALREADY_USED")
    start = threading.Barrier(8)

    def one(_) -> None:
        with Session(engine) as session:
            start.wait(10)
            alerts.after_check(session, pack.unit_id)

    with ThreadPoolExecutor(8) as threads:
        list(threads.map(one, range(8)))
    alert = pack.alerts()["R1"]
    assert (alert.times, alert.evidence) == (1, {"already_used": 2})


def test_the_checks_of_one_pack_are_judged_one_after_the_other(pack, engine):
    """The second one reads only when the first is done, and so never stores something older."""
    pack.add(0, B, "REDEEM", "RIGHT", "ALREADY_USED")
    with Session(engine) as first, ThreadPoolExecutor(1) as thread:
        alerts.lock_pack(first, pack.unit_id)
        second = thread.submit(alerts.after_check, pack.db, pack.unit_id)
        time.sleep(0.2)
        assert not second.done()
        first.execute(update(ScanRecord).values(result="READY"))
        first.commit()
        second.result(10)
    assert pack.rows(SuspiciousActivity) == []


def test_other_packs_do_not_wait(pack, engine):
    pack.add(0, B, "REDEEM", "RIGHT", "ALREADY_USED")
    with Session(engine) as other:
        alerts.lock_pack(other, uuid.uuid4())
        pack.judge()
    assert set(pack.alerts()) == {"R1"}


# --- After a case ---


def test_after_a_case_is_closed_only_new_checks_count(pack, caplog):
    for device in (A, B, C, D):
        pack.add(3, device)
    pack.add(2, B, "REDEEM", "RIGHT", "ALREADY_USED")
    pack.judge()
    assert set(pack.alerts()) == {"R1", "R4"}
    case = pack.close_case()
    pack.judge()  # nothing new was checked
    assert caplog.records == []
    pack.add(0)
    pack.judge()
    assert pack.alerts() == {}
    pack.add(0, B, "REDEEM", "RIGHT", "ALREADY_USED")
    pack.judge()
    (alert,) = pack.alerts().values()
    assert (alert.rule_code, alert.evidence, alert.times) == ("R1", {"already_used": 1}, 1)
    settled = [row for row in pack.rows(SuspiciousActivity) if row.investigation_id == case]
    assert sorted(row.rule_code for row in settled) == ["R1", "R4"]


def test_the_last_of_several_cases_counts(pack):
    pack.add(5, B, "REDEEM", "RIGHT", "ALREADY_USED")
    pack.close_case()
    pack.close_case(func.now() - timedelta(minutes=30))
    pack.add(0)
    pack.judge()
    assert pack.alerts() == {}


def test_a_check_at_the_moment_of_closing_is_settled(pack):
    pack.add(1, B, "REDEEM", "RIGHT", "ALREADY_USED")
    pack.close_case(pack.scans()[0].scanned_at)
    pack.judge()
    assert pack.alerts() == {}


def test_a_case_settles_nothing_of_another_pack(pack):
    other = pack.another()
    for each in (pack, other):
        each.add(1, B, "REDEEM", "RIGHT", "ALREADY_USED")
    other.close_case()
    for each in (pack, other):
        each.judge()
    assert (set(pack.alerts()), set(other.alerts())) == ({"R1"}, set())


def test_an_open_case_hides_nothing(pack):
    person = pack.db.scalar(select(User.id).limit(1))
    pack.db.add(Investigation(unit_id=pack.unit_id, opened_by=person, status="OPEN"))
    pack.db.commit()
    pack.add(1, B, "REDEEM", "RIGHT", "ALREADY_USED")
    pack.judge()
    assert set(pack.alerts()) == {"R1"}


# --- The score ---


def expected_score(pack, newest: int) -> float:
    """Of the newest checks only, worked out here once more."""
    read = alerts.load_pack(pack.db, pack.unit_id)
    pack.db.rollback()
    checks = read.checks[-newest:]
    row = features.of(alerts.Pack(checks, None, None, None), checks[-1].at)
    return MODEL.score(row)


def test_above_the_limit_the_score_raises_an_alert(pack, monkeypatch):
    use_limit(monkeypatch, 0.01)
    pack.add(1)
    pack.add(0)
    pack.judge()
    (alert,) = pack.alerts().values()
    assert (alert.rule_code, alert.severity, alert.evidence) == ("SCORE", "LOW", {})
    assert alert.anomaly_score == expected_score(pack, 2)
    assert alert.model_version == MODEL.version


def test_a_harmless_check_changes_only_the_score_of_that_alert(pack, monkeypatch):
    use_limit(monkeypatch, 0.01)
    pack.add(9)
    pack.judge()
    first = pack.alerts()["SCORE"]
    kept = (first.id, first.times, first.last_seen_at)
    before = first.anomaly_score
    pack.add(0)
    pack.judge()
    again = pack.alerts()["SCORE"]
    assert (again.id, again.times, again.last_seen_at) == kept
    assert again.anomaly_score == expected_score(pack, 2) != before


def test_a_score_at_the_limit_raises_nothing(pack, monkeypatch):
    pack.add()
    use_limit(monkeypatch, expected_score(pack, 1))
    pack.judge()
    assert pack.rows(SuspiciousActivity) == []


def test_every_open_alert_has_the_latest_score(pack):
    pack.add(9, B, "REDEEM", "RIGHT", "ALREADY_USED")
    pack.judge()
    before = pack.alerts()["R1"].anomaly_score
    assert before == expected_score(pack, 1)
    pack.add(1, A, "REDEEM", "RIGHT", "NO_SALE")
    pack.judge()
    now = pack.alerts()
    assert {row.anomaly_score for row in now.values()} == {expected_score(pack, 2)} != {before}
    assert set(now) == {"R1", "R2"}
    # The score alone is no new evidence.
    assert now["R1"].times == 1 and now["R1"].last_seen_at < now["R2"].last_seen_at


def test_the_score_goes_to_the_alerts_of_its_own_pack(pack):
    other = pack.another()
    for each in (pack, other):
        each.add(9, B, "REDEEM", "RIGHT", "ALREADY_USED")
        each.judge()
    before = pack.alerts()["R1"].anomaly_score
    other.add(1, C)
    other.judge()
    assert other.alerts()["R1"].anomaly_score == expected_score(other, 2) != before
    assert pack.alerts()["R1"].anomaly_score == before


def test_a_settled_alert_keeps_its_score_and_the_score_starts_again(pack):
    pack.add(9, B, "REDEEM", "RIGHT", "ALREADY_USED")
    pack.add(8, C)
    pack.judge()
    settled = pack.alerts()["R1"].anomaly_score
    pack.close_case()
    pack.add(0, B, "REDEEM", "RIGHT", "ALREADY_USED")
    pack.judge()
    (old,) = [row for row in pack.rows(SuspiciousActivity) if row.investigation_id]
    assert old.anomaly_score == settled
    assert pack.alerts()["R1"].anomaly_score == expected_score(pack, 1)


@pytest.fixture
def real_model(monkeypatch):
    """alerts.model() itself, which has not read anything yet."""
    monkeypatch.undo()
    alerts.read_model.cache_clear()
    yield monkeypatch
    monkeypatch.undo()
    alerts.read_model.cache_clear()


def test_the_model_is_read_once(real_model, pack):
    reads = []
    load = forest.load
    real_model.setattr(forest, "load", lambda path: reads.append(path) or load(path))
    for _ in range(3):
        pack.add()
        pack.judge()
    assert reads == [forest.MODEL]


@pytest.mark.parametrize("content", [None, "", "[]", '{"format": 1}', "\udcff"])
def test_without_a_usable_model_the_rules_go_on(real_model, pack, tmp_path, caplog, content):
    file = tmp_path / "model.json"
    if content is not None:
        file.write_text(content, errors="surrogateescape")
    real_model.setattr(forest, "MODEL", file)
    for _ in range(3):
        pack.add(0, B, "REDEEM", "RIGHT", "ALREADY_USED")
        pack.judge()
    alert = pack.alerts()["R1"]
    assert (alert.times, alert.anomaly_score, alert.model_version) == (3, None, None)
    (line,) = caplog.records  # once, not at every check
    assert line.levelno == logging.ERROR and line.exc_info is None


# --- After every check that is stored ---


def test_every_kind_of_check_is_judged_after_it_is_stored(pack, monkeypatch):
    judged = []

    def look(session, unit_id):
        assert not session.in_transaction()
        judged.append((unit_id, len(pack.scans())))

    monkeypatch.setattr(verification.alerts, "after_check", look)
    pack.scan()
    assert pack.redeem(WRONG) == "WRONG_CODE"
    assert pack.redeem() == "PASSED"
    assert judged == [(pack.unit_id, count) for count in (1, 2, 3)]


def test_a_second_use_is_an_alert_at_once(pack):
    pack.scan()
    assert pack.redeem() == "PASSED"
    assert pack.rows(SuspiciousActivity) == []
    assert pack.redeem(device=OTHER_DEVICE) == "ALREADY_USED"
    assert set(pack.alerts()) == {"R1"}


def test_a_check_that_could_not_be_stored_is_not_judged(pack, monkeypatch):
    monkeypatch.setattr(verification.alerts, "after_check", lambda *_: pytest.fail("judged"))

    def full(*args, **kwargs):
        raise OperationalError("INSERT", {}, psycopg.OperationalError("full"))

    with monkeypatch.context() as broken:
        broken.setattr(verification, "new_reference", full)
        assert pack.scan().json()["reference"] is None
    # Signed, but of a pack that we do not know.
    check = verification.LabelCheck("NOT_REGISTERED", unit_code="X")
    assert verification.store(
        pack.db, check, DEVICE, stage="SCAN", code_result="NONE", result="NOT_REGISTERED"
    )


def test_a_refused_pack_has_no_alert_and_is_removed(pack):
    """Its label was scanned many times while the registration was not settled."""
    pack.instead[UNIT_READ] = refusal(404, "NOT_FOUND")
    assert [pack.result() for _ in range(7)] == ["NOT_REGISTERED"] * 7
    assert pack.rows(SuspiciousActivity) == []
    (unit,) = pack.rows(MedicineUnit)
    row = BlockchainTransaction(
        function_name=REGISTER_UNITS, entity_type="unit_group", entity_id=str(unit.group_id),
        idempotency_key=uuid.uuid4(), request_hash="0" * 64, status="PENDING",
    )  # fmt: skip
    pack.db.add(row)
    pack.db.commit()
    assert service.settle(pack.db, row.id, REGISTER_UNITS, "FAILED", error_code="RECALLED")
    assert pack.rows(MedicineUnit) == []
    assert [scan.unit_id for scan in pack.scans()] == [None] * 7


def test_the_database_role_of_the_api_may_do_all_of_it(role_engine, engine):
    with Session(engine) as owner:
        app, ledger = create_app(), FakeLedger()
        app.state.gateway = ledger.client()
        pack = JudgedPack((app, ledger, owner))
        pack.redeem()
        for _ in range(2):  # a new alert, then a changed one
            pack.redeem(device=OTHER_DEVICE)
        alert = pack.alerts()["R1"]
        assert alert.times == 2 and alert.anomaly_score is not None


# --- When it fails ---


@pytest.fixture
def broken_alert(pack, engine):
    """Lets the database itself fail each new alert with this statement."""

    def fail_with(statement):
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE FUNCTION fail_alert() RETURNS trigger LANGUAGE plpgsql AS"
                f" $$ BEGIN {statement}; RETURN NEW; END $$"
            )
            connection.exec_driver_sql(
                "CREATE TRIGGER fail_alert BEFORE INSERT ON suspicious_activities"
                " FOR EACH ROW EXECUTE FUNCTION fail_alert()"
            )

    yield fail_with
    pack.db.rollback()  # its open transaction would keep the table from being changed
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP FUNCTION IF EXISTS fail_alert CASCADE")


def answers_as_before(pack, caplog, ending: str) -> None:
    """A second use, for which R1 is raised, is answered as without detection."""
    caplog.clear()
    pack.unit["status"] = "REDEEMED"
    assert pack.redeem(device=OTHER_DEVICE) == "ALREADY_USED"
    assert pack.last["pack"]["batchNo"] == "B-1"
    assert pack.scans()[-1].reference == pack.last["reference"]
    (line,) = [each for each in caplog.records if each.levelno >= logging.ERROR]
    assert line.getMessage().startswith("a pack was not judged: ")
    assert line.getMessage().endswith(ending) and line.exc_info is None
    for secret in (UNIT, str(pack.unit_id), OTHER_DEVICE):
        assert secret not in caplog.text
    assert pack.rows(SuspiciousActivity) == []
    # Nothing is left open, and the next check is judged as usual.
    assert get_engine().pool.checkedout() == 0


@pytest.mark.parametrize("state", ["53100", "25006", "23514", "40P01"])
def test_a_database_that_refuses_the_alert_changes_nothing(pack, broken_alert, caplog, state):
    broken_alert(f"RAISE USING ERRCODE = '{state}', MESSAGE = NEW.unit_id::text")
    answers_as_before(pack, caplog, f"({state})")


def test_a_connection_that_is_lost_changes_nothing(pack, broken_alert, caplog):
    broken_alert("PERFORM pg_terminate_backend(pg_backend_pid())")
    answers_as_before(pack, caplog, "(57P01)")


@pytest.mark.parametrize("place", ["load_pack", "judge", "lock_pack", "raise_alerts"])
def test_a_fault_in_our_own_code_changes_nothing(pack, monkeypatch, caplog, place):
    def fault(*args, **kwargs):
        raise KeyError(UNIT)

    with monkeypatch.context() as broken:
        broken.setattr(alerts, place, fault)
        answers_as_before(pack, caplog, "KeyError (no SQLSTATE)")
    assert pack.redeem(device=OTHER_DEVICE) == "ALREADY_USED"
    assert pack.alerts()["R1"].evidence == {"already_used": 2}


def test_a_score_that_fails_leaves_the_rules(pack, monkeypatch, caplog):
    def fault(*args):
        raise ValueError(UNIT)

    monkeypatch.setattr(features, "of", fault)
    pack.add(0, B, "REDEEM", "RIGHT", "ALREADY_USED")
    pack.judge()
    assert pack.alerts()["R1"].anomaly_score is None
    (line,) = caplog.records
    assert UNIT not in line.getMessage() and line.exc_info is None


def test_the_session_is_usable_after_a_rollback_that_fails_too(pack, monkeypatch):
    def lost(*args, **kwargs):
        raise OperationalError("SELECT", {}, psycopg.OperationalError("lost"))

    pack.add()
    with monkeypatch.context() as broken:
        broken.setattr(alerts, "load_pack", lost)
        broken.setattr(Session, "rollback", lost)
        alerts.after_check(pack.db, pack.unit_id)
    assert not pack.db.in_transaction()
    assert pack.db.scalar(select(func.count()).select_from(ScanRecord)) == 1


def test_a_wrong_code_is_still_told_and_counted(pack, monkeypatch, caplog):
    def lost(*args):
        raise OperationalError("SELECT", {}, psycopg.OperationalError("lost"))

    monkeypatch.setattr(alerts, "load_pack", lost)
    assert pack.redeem(WRONG) == "WRONG_CODE"
    assert code_of(pack.scan())[0] == 200


# --- When it takes too long ---


def test_the_limits_stay_under_three_seconds():
    assert max(alerts.STATEMENT_MS, alerts.LOCK_MS) <= alerts.TRANSACTION_MS
    assert alerts.PLACE_MS + alerts.TRANSACTION_MS < 3000


@pytest.fixture
def short_limits(monkeypatch):
    monkeypatch.setattr(alerts, "LOCK_MS", 100)
    monkeypatch.setattr(alerts, "STATEMENT_MS", 200)
    monkeypatch.setattr(alerts, "TRANSACTION_MS", 500)


@pytest.mark.parametrize(
    "hold, state",
    [
        ("lock_pack", "55P03"),
        ("LOCK TABLE suspicious_activities IN EXCLUSIVE MODE", "55P03"),
    ],
)
def test_a_lock_is_not_waited_for_long(pack, engine, short_limits, caplog, hold, state):
    with Session(engine) as other:
        if hold == "lock_pack":
            alerts.lock_pack(other, pack.unit_id)
        else:
            other.execute(text(hold))
        answers_as_before(pack, caplog, f"({state})")


def test_a_slow_statement_is_stopped(pack, broken_alert, short_limits, caplog):
    broken_alert("PERFORM pg_sleep(5)")
    answers_as_before(pack, caplog, "(57014)")


def test_many_statements_are_stopped_together(pack, monkeypatch, short_limits, caplog):
    """Each is within its own limit, and only the sum is too much."""

    def slow(session, unit_id):
        for _ in range(100):
            session.execute(text("SELECT pg_sleep(0.05)"))

    monkeypatch.setattr(alerts, "load_pack", slow)
    answers_as_before(pack, caplog, "(25P04)")


def test_the_limits_end_with_the_judging(pack, engine, caplog):
    names = ("lock_timeout", "statement_timeout", "transaction_timeout")

    def limits(session) -> list[str]:
        found = [session.scalar(text(f"SHOW {name}")) for name in names]
        session.rollback()
        return found

    pack.add()
    # One connection for all of it, as the next request would get it from the pool.
    with engine.connect() as connection, Session(connection) as session:
        alerts.after_check(session, pack.unit_id)
        assert limits(session) == ["0", "0", "0"]
    assert caplog.records == []


def test_a_later_statement_may_take_longer_than_all_the_judging(pack, engine, short_limits, caplog):
    pack.add()
    with engine.connect() as connection, Session(connection) as session:
        alerts.after_check(session, pack.unit_id)
        slow = text("SELECT pg_backend_pid(), pg_sleep(0.7)")
        used = session.scalar(text("SELECT pg_backend_pid()"))
        assert session.scalar(slow) == used
    assert caplog.records == []


# --- Many at once ---


@pytest.fixture
def places(monkeypatch):
    """New ones for the test, so that a fault in it takes none from the others."""
    fresh = threading.BoundedSemaphore(alerts.PLACES)
    monkeypatch.setattr(alerts, "places", fresh)
    return fresh


def free(places) -> int:
    count = 0
    while places.acquire(blocking=False):
        count += 1
    for _ in range(count):
        places.release()
    return count


def test_most_connections_stay_free_for_other_requests():
    assert alerts.PLACES == 4 < get_engine().pool.size()


def test_without_a_free_place_the_pack_is_not_judged(pack, places, monkeypatch, caplog):
    monkeypatch.setattr(alerts, "PLACE_MS", 100)
    for _ in range(alerts.PLACES):
        places.acquire()

    class Untouched:
        def __getattr__(self, name):
            pytest.fail(f"the session was used: {name}")

    began = time.monotonic()
    alerts.after_check(Untouched(), pack.unit_id)
    # Far less than without a limit, but nothing that a slow computer could miss.
    assert 0.09 < time.monotonic() - began < 5
    answers_as_before(pack, caplog, "too many at once")
    # None that it did not take was given back.
    assert free(places) == 0
    places.release()
    assert pack.redeem(device=OTHER_DEVICE) == "ALREADY_USED"
    assert set(pack.alerts()) == {"R1"}


def test_a_place_is_given_back_also_after_an_error(pack, places, monkeypatch):
    pack.add()
    pack.judge()
    assert free(places) == alerts.PLACES

    def fault(*args):
        assert free(places) == alerts.PLACES - 1
        raise KeyError(UNIT)

    monkeypatch.setattr(alerts, "load_pack", fault)
    for _ in range(alerts.PLACES + 1):
        pack.judge()
    assert free(places) == alerts.PLACES
