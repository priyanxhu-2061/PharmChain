"""What the regulator reads: packs with alerts, one pack with its checks, and a check by its
reference. Cases have their own tests (test_investigations.py)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from conftest import FakeLedger, browser, log_in, make_user, statements_run
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from test_alerts import JudgedPack
from test_alerts import quiet_model as quiet_model  # a fixture
from test_batches import MAKER
from test_migrate import role_engine as role_engine  # a fixture
from test_redeem import A, B, C, D
from test_verify import UNIT, code_of

from app.core.db import get_engine
from app.main import create_app
from app.models import (
    BlockchainTransaction,
    MedicineUnit,
    Organisation,
    Redemption,
    ScanRecord,
    SuspiciousActivity,
)
from app.services import investigations
from app.services.effects import RECORD_SALE, REDEEM

ALERTS, CHECKS, CASES = (f"/api/v1/{name}" for name in ("alerts", "checks", "investigations"))
CLERK = "clerk@regulator.medishield.example"
OTHERS = {
    "maker": MAKER,
    "distributor": "clerk@distributor.medishield.example",
    "pharmacy": "clerk@pharmacy.medishield.example",
}
START = datetime(2026, 12, 1, 8, tzinfo=UTC)


class WatchedPack(JudgedPack):
    """A pack on the ledger, with a signed-in regulator."""

    def __init__(self, live) -> None:
        super().__init__(live)
        make_user(self.db, OTHERS["pharmacy"], "PharmacyMSP", "PHARMACY")
        self.change(MedicineUnit, synced_at=func.now())
        self.regulator = self.signed_in(CLERK)

    def signed_in(self, email: str):
        client = browser(self.app)
        assert log_in(client, email).status_code == 200
        return client

    def get(self, path: str):
        response = self.regulator.get(path)
        assert response.status_code == 200, response.text
        return response.json()

    def seen(self) -> dict:
        return self.get(f"{ALERTS}/{UNIT}")

    def more(self, *unit_codes: str) -> dict[str, uuid.UUID]:
        """Other packs of the same group."""
        self.db.rollback()
        first = self.db.get_one(MedicineUnit, self.unit_id)
        ids = {code: uuid.uuid4() for code in unit_codes}
        self.db.add_all(
            MedicineUnit(
                id=unit_id, unit_code=code, batch_id=first.batch_id, group_id=first.group_id,
                data_hash="0" * 64, owner_id_cache=first.owner_id_cache, status_cache="SOLD",
                synced_at=func.now(),
            )
            for code, unit_id in ids.items()
        )  # fmt: skip
        self.db.commit()
        return ids

    def alert(self, unit_id, rule="R1", severity="HIGH", score=0.5, last=0, **more) -> None:
        """An alert straight into the table, last seen so many hours after START."""
        self.db.rollback()
        values = {
            "evidence": {}, "created_at": START, "last_seen_at": START + timedelta(hours=last),
            "model_version": None if score is None else "m",
        }  # fmt: skip
        self.db.add(
            SuspiciousActivity(
                unit_id=unit_id, rule_code=rule, severity=severity, anomaly_score=score,
                **values | more,
            )
        )  # fmt: skip
        self.db.commit()


@pytest.fixture
def pack(live):
    return WatchedPack(live)


# --- For whom ---

PATHS = [
    ("GET", ALERTS, None),
    ("GET", f"{ALERTS}/{UNIT}", None),
    ("GET", f"{CHECKS}/K7QM2XPA", None),
    ("GET", CASES, None),
    ("POST", CASES, {"unitCode": UNIT}),
    ("POST", f"{CASES}/{uuid.uuid4()}/close", {"decision": "INCONCLUSIVE", "notes": "n"}),
]


@pytest.mark.parametrize("method, path, body", PATHS)
def test_only_the_regulator_gets_an_answer(pack, method, path, body):
    for email in OTHERS.values():
        answer = pack.signed_in(email).request(method, path, json=body)
        assert code_of(answer) == (403, "FORBIDDEN")
    nobody = browser(pack.app).request(method, path, json=body)
    assert code_of(nobody) == (401, "NOT_AUTHENTICATED")


@pytest.mark.parametrize("method, path, body", [each for each in PATHS if each[0] == "POST"])
def test_a_write_needs_the_csrf_header(pack, method, path, body):
    del pack.regulator.headers["X-CSRF-Token"]
    assert code_of(pack.regulator.request(method, path, json=body)) == (403, "CSRF_FAILED")


def test_no_path_asks_the_ledger(pack):
    pack.add(0, B, "REDEEM", "RIGHT", "ALREADY_USED")
    pack.judge()
    before = len(pack.ledger.calls)
    reference = pack.seen()["checks"][0]["reference"].upper()
    case = pack.regulator.post(CASES, json={"unitCode": UNIT}).json()
    for method, path, body in PATHS:
        path = path.replace(path.split("/")[-2], case["id"]) if path.endswith("close") else path
        pack.regulator.request(method, path.replace("K7QM2XPA", reference), json=body)
    assert len(pack.ledger.calls) == before


def test_the_database_role_of_the_api_may_do_all_of_it(role_engine, engine):
    with Session(engine) as owner:
        app, ledger = create_app(), FakeLedger()
        app.state.gateway = ledger.client()
        pack = WatchedPack((app, ledger, owner))
        pack.add(0, B, "REDEEM", "RIGHT", "ALREADY_USED")
        pack.judge()
        case = pack.regulator.post(CASES, json={"unitCode": UNIT})
        assert case.status_code == 201
        closed = pack.regulator.post(
            f"{CASES}/{case.json()['id']}/close", json={"decision": "INCONCLUSIVE", "notes": "n"}
        )
        assert closed.status_code == 200
        assert len(pack.get(CASES)) == 1 and pack.get(ALERTS) == []
        assert [each["rule"] for each in pack.seen()["settledAlerts"]] == ["R1"]


# --- The list ---


def test_a_pack_with_alerts_is_listed_once(pack):
    pack.alert(pack.unit_id, "SCORE", "LOW", 0.71, last=1)
    pack.alert(pack.unit_id, "R5", "LOW", 0.71, last=5)
    pack.alert(pack.unit_id, "R3", "MEDIUM", 0.71, last=2, created_at=START - timedelta(days=1))
    pack.alert(pack.unit_id, "R7", "HIGH", 0.71, last=3)
    pack.alert(pack.unit_id, "R2", "HIGH", 0.71, last=4)
    expected = {
        "unitCode": UNIT,
        "medicineCode": pack.printed["m"],
        "brandName": "Calmol",
        "strength": "500 mg",
        "batchNo": "B-1",
        "severity": "HIGH",
        "rules": ["R2", "R7", "R3", "R5", "SCORE"],
        "anomalyScore": 0.71,
        "firstSeenAt": "2026-11-30T08:00:00Z",
        "lastSeenAt": "2026-12-01T13:00:00Z",
        "caseOpen": False,
    }
    assert pack.get(ALERTS) == [expected]
    pack.regulator.post(CASES, json={"unitCode": UNIT})
    assert pack.get(ALERTS) == [expected | {"caseOpen": True}]


def test_the_order_is_severity_then_score_then_the_last_time(pack):
    alerts = {
        "LOW-HIGH-SCORE": ("R5", "LOW", 0.9, 9),
        "MEDIUM": ("R3", "MEDIUM", 0.8, 9),
        "HIGH-NO-SCORE": ("R1", "HIGH", None, 9),
        "HIGH-LATER": ("R1", "HIGH", 0.5, 3),
        # Alike in all but the code, and not stored in its order.
        "HIGH-SAME-TIME": ("R1", "HIGH", 0.5, 2),
        "HIGH-EARLIER": ("R1", "HIGH", 0.5, 2),
        "HIGH-SCORE": ("R1", "HIGH", 0.6, 1),
    }
    ids = pack.more(*alerts)
    for code, alert in alerts.items():
        pack.alert(ids[code], *alert)
    order = [
        "HIGH-SCORE", "HIGH-LATER", "HIGH-EARLIER", "HIGH-SAME-TIME", "HIGH-NO-SCORE", "MEDIUM",
        "LOW-HIGH-SCORE",
    ]  # fmt: skip
    assert [each["unitCode"] for each in pack.get(ALERTS)] == order
    parts = [pack.get(f"{ALERTS}?limit=3&offset={start}") for start in (0, 3, 6)]
    assert [each["unitCode"] for part in parts for each in part] == order


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1"])
def test_a_page_has_limits(pack, query):
    for path in (ALERTS, CASES):
        assert code_of(pack.regulator.get(f"{path}?{query}")) == (400, "INVALID_INPUT")


def test_settled_alerts_and_packs_without_any_are_not_listed(pack):
    pack.alert(pack.unit_id)
    pack.close_case()
    pack.more("NOTHING")
    assert pack.get(ALERTS) == []
    # Only the open one counts for the pack.
    pack.alert(pack.unit_id, "R5", "LOW", last=7)
    (listed,) = pack.get(ALERTS)
    assert (listed["severity"], listed["rules"], listed["caseOpen"]) == ("LOW", ["R5"], False)


def test_the_list_asks_as_often_for_many_packs_as_for_one(pack):
    pack.alert(pack.unit_id)
    engine = get_engine()

    class Bound:
        def get_bind(self):
            return engine

    one = statements_run(Bound(), lambda: pack.get(ALERTS))
    for unit_id in pack.more(*(f"U-{number}" for number in range(60))).values():
        pack.alert(unit_id)
        pack.alert(unit_id, "R4", "MEDIUM")
    assert statements_run(Bound(), lambda: pack.get(f"{ALERTS}?limit=100")) == one


# --- One pack ---


def test_a_pack_without_alerts_is_shown_too(pack):
    assert pack.seen() == {
        "unitCode": UNIT,
        "medicineCode": pack.printed["m"],
        "brandName": "Calmol",
        "strength": "500 mg",
        "batchNo": "B-1",
        "batchId": str(pack.batch_id),
        "genericName": "Paracetamol",
        "dosageForm": "tablet",
        "expiryDate": "2028-01-31",
        "manufacturerMsp": "ManufacturerMSP",
        "onLedger": True,
        "sale": None,
        "usedAt": None,
        "openAlerts": [],
        "settledAlerts": [],
        "checks": [],
        "moreChecks": False,
        "cases": [],
    }


def test_an_unknown_pack_is_not_found(pack):
    assert code_of(pack.regulator.get(f"{ALERTS}/NOBODY")) == (404, "NOT_FOUND")


def test_a_pack_that_waits_for_the_ledger_says_so(pack):
    pack.change(MedicineUnit, synced_at=None)
    assert pack.seen()["onLedger"] is False


@pytest.mark.parametrize("status", ["PENDING", "FAILED", "COMMITTED"])
def test_a_sale_and_a_use_are_shown_once_the_ledger_has_them(pack, status):
    row_id = pack.record(RECORD_SALE, status)
    pack.record(REDEEM, status)
    pharmacy = pack.db.scalar(select(Organisation).where(Organisation.msp_id == "PharmacyMSP")).id
    pack.db.execute(
        text("UPDATE sales SET pharmacy_id = :pharmacy WHERE id = :id"),
        {"pharmacy": pharmacy, "id": row_id},
    )
    pack.db.commit()
    seen = pack.seen()
    if status != "COMMITTED":
        assert (seen["sale"], seen["usedAt"]) == (None, None)
        return
    assert set(seen["sale"]) == {"pharmacyMsp", "soldAt"}
    assert seen["sale"]["pharmacyMsp"] == "PharmacyMSP"
    (use,) = pack.rows(Redemption)
    assert datetime.fromisoformat(seen["usedAt"]) == use.redeemed_at


def test_alerts_are_shown_as_they_are_stored(pack):
    pack.alert(pack.unit_id, "R3", "MEDIUM", None, evidence={"wrong_codes": 3, "hours": 24})
    case = pack.close_case()
    pack.alert(pack.unit_id, "R5", "LOW", 0.4, last=6, times=2, evidence={"scans": 6})
    pack.alert(pack.unit_id, "R1", "HIGH", 0.4, last=5, evidence={"already_used": 1})
    pack.alert(pack.more("ANOTHER")["ANOTHER"], "R2")
    seen = pack.seen()
    assert seen["settledAlerts"] == [
        {
            "rule": "R3",
            "severity": "MEDIUM",
            "evidence": {"wrong_codes": 3, "hours": 24},
            "anomalyScore": None,
            "times": 1,
            "firstSeenAt": "2026-12-01T08:00:00Z",
            "lastSeenAt": "2026-12-01T08:00:00Z",
            "caseId": str(case),
        }
    ]
    first, second = seen["openAlerts"]
    assert (first["rule"], first["caseId"], first["anomalyScore"]) == ("R1", None, 0.4)
    assert (second["rule"], second["times"], second["evidence"]) == ("R5", 2, {"scans": 6})
    assert [each["id"] for each in seen["cases"]] == [str(case)]


def test_checks_are_shown_newest_first_with_letters_for_devices(pack):
    pack.add(9, C)
    pack.add(8, A, "REDEEM", "WRONG", "WRONG_CODE")
    pack.add(7, C, "REDEEM", "RIGHT", "PASSED")
    pack.add(6, None)
    pack.add(5, B)
    checks = pack.seen()["checks"]
    assert [each["device"] for each in checks] == [
        "Device D", "Device C", "Device A", "Device B", "Device A",
    ]  # fmt: skip
    wrong = pack.scans()[1]
    assert datetime.fromisoformat(checks[3].pop("checkedAt")) == wrong.scanned_at
    assert checks[3] == {
        "device": "Device B",
        "stage": "REDEEM",
        "codeResult": "WRONG",
        "result": "WRONG_CODE",
        "reference": wrong.reference,
    }


def test_the_newest_100_checks_are_shown_with_letters_from_the_newest_500(pack):
    week = 7 * 24 * 60
    pack.add(week + 1, B)  # the 501st
    pack.add(week, C)
    pack.add_many(498)  # by A
    pack.add(1, D)
    seen = pack.seen()
    assert len(seen["checks"]) == 100 and seen["moreChecks"] is True
    assert [each["device"] for each in seen["checks"][:2]] == ["Device C", "Device B"]
    times = [each["checkedAt"] for each in seen["checks"]]
    assert times == sorted(times, reverse=True)


@pytest.mark.parametrize("stored, more", [(100, False), (101, True)])
def test_a_hundred_checks_are_shown_and_one_more_is_mentioned(pack, stored, more):
    pack.add_many(stored)
    seen = pack.seen()
    assert len(seen["checks"]) == 100 and seen["moreChecks"] is more


def test_after_z_comes_aa():
    names = {0: "A", 25: "Z", 26: "AA", 51: "AZ", 52: "BA", 499: "SF"}
    assert {number: investigations.letters(number) for number in names} == names


def test_no_answer_holds_a_device(pack):
    for number, device in enumerate((A, B, C, D)):
        pack.add(number, device, "REDEEM", "RIGHT", "ALREADY_USED")
    pack.record(REDEEM, "COMMITTED")
    pack.judge()
    reference = pack.seen()["checks"][0]["reference"]
    opened = pack.regulator.post(CASES, json={"unitCode": UNIT})
    paths = [ALERTS, f"{ALERTS}/{UNIT}", CASES, f"{CHECKS}/{reference}"]
    closed = pack.regulator.post(
        f"{CASES}/{opened.json()['id']}/close", json={"decision": "SUSPECTED_COPY", "notes": "n"}
    )
    told = [opened.text, closed.text, *(pack.regulator.get(path).text for path in paths)]
    for answer in told:
        # Shorter parts would show it too.
        assert not any(device[:16] in answer.lower() for device in (A, B, C, D))
        assert "hash" not in answer.lower()


# --- A check by its reference ---


def stored(pack, reference="K7QM2XPA", **more) -> ScanRecord:
    values = {"unit_id": pack.unit_id, "submitted_code": UNIT, "result": "READY"} | more
    scan = ScanRecord(stage="SCAN", code_result="NONE", reference=reference, **values)
    pack.db.rollback()
    pack.db.add(scan)
    pack.db.commit()
    return scan


@pytest.mark.parametrize("typed", ["K7QM2XPA", "k7qm2xpa", "K7QM-2XPA", " k7qm 2xpa "])
def test_a_check_is_found_as_the_buyer_quotes_it(pack, typed):
    scan = stored(pack)
    stored(pack, "K7QM2XPB", result="PASSED")
    answer = pack.get(f"{CHECKS}/{typed}")
    assert datetime.fromisoformat(answer.pop("checkedAt")) == scan.scanned_at
    assert answer == {"unitCode": UNIT, "result": "READY", "packKnown": True}


def test_a_check_of_a_pack_that_we_do_not_have_is_found(pack):
    """Its label was signed, but the pack is not registered, or was refused and removed."""
    stored(pack, unit_id=None, submitted_code="GONE", result="NOT_REGISTERED")
    answer = pack.get(f"{CHECKS}/K7QM2XPA")
    assert (answer["unitCode"], answer["packKnown"]) == ("GONE", False)


@pytest.mark.parametrize(
    "typed",
    [
        "K7QM2XPB", "K7QM2XP", "K7QM2XPAA", "K7QM2XP0", "%00", "K7QM%002XP", "--------",
        "x" * 3000, "क",
    ],
)  # fmt: skip
def test_any_other_reference_is_not_found(pack, typed):
    stored(pack)
    assert code_of(pack.regulator.get(f"{CHECKS}/{typed}")) == (404, "NOT_FOUND")


def test_a_real_check_is_found_by_the_reference_that_was_told(pack):
    reference = pack.scan().json()["reference"]
    assert pack.get(f"{CHECKS}/{reference}")["unitCode"] == UNIT
    assert pack.rows(BlockchainTransaction) == []
