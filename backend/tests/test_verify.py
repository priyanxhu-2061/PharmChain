"""The buyer's check of a label: POST /api/v1/verify/scan. Nobody is signed in."""

import base64
import hashlib
import json
import logging
import uuid
from datetime import UTC, date, datetime, timedelta

import httpx
import jwt
import psycopg
import pytest
from conftest import browser, make_user, refusal
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from test_batches import MAKER, make_medicine, stopped

from app.core import codes
from app.core.db import get_engine
from app.core.hashing import batch_hash, unit_hash
from app.models import (
    Medicine,
    MedicineBatch,
    MedicineUnit,
    Organisation,
    Role,
    ScanRecord,
    ScratchVerifier,
    UnitGroup,
)
from app.services import verification

SCAN = "/api/v1/verify/scan"
UNIT = "GEZDGNBVGY3TQOJQGEZDGNBVGY"
# 43 characters of base64url, as a browser writes 32 random bytes.
DEVICE = base64.urlsafe_b64encode(bytes(range(200, 232))).decode().rstrip("=")
MAKER_KEY, OTHER_KEY = (ec.generate_private_key(ec.SECP256R1()) for _ in range(2))
OTHER_CURVE = ec.generate_private_key(ec.SECP384R1())
KEY_READ, UNIT_READ, BATCH_READ = "GetOrganisation", "VerifyMedicine", "GetBatch"
NO_RESULT = (503, "LEDGER_UNAVAILABLE")


def public_pem(key) -> str:
    return (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )


def encoded(content: bytes) -> str:
    return base64.urlsafe_b64encode(content).decode().rstrip("=")


def signed(fields: dict, key=MAKER_KEY) -> str:
    """A label as the gateway makes it."""
    payload = json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    r, s = decode_dss_signature(key.sign(payload, ec.ECDSA(hashes.SHA256())))
    return f"{encoded(payload)}.{encoded(r.to_bytes(32) + s.to_bytes(32))}"


def answering(result):
    return lambda call: httpx.Response(200, json={"result": result, "txId": None})


def today() -> date:
    return datetime.now(UTC).date()


class Pack:
    """One pack that is right in every way, in our database and on a pretended ledger."""

    def __init__(self, live, batch_no="B-1", expiry=date(2028, 1, 31)) -> None:
        self.app, self.ledger, self.db = live
        db = self.db
        maker = make_user(db, MAKER)
        make_user(db, "clerk@regulator.medishield.example", "RegulatorMSP", "REGULATOR")
        make_user(db, "clerk@distributor.medishield.example", "DistributorMSP", "DISTRIBUTOR")
        medicine = make_medicine(db, maker.organisation_id)
        batch = MedicineBatch(
            id=uuid.uuid4(), medicine_id=medicine.id, batch_no=batch_no,
            manufacture_date=date(2024, 1, 31), expiry_date=expiry, data_hash="",
        )  # fmt: skip
        batch.data_hash = batch_hash(batch, medicine, "ManufacturerMSP")
        db.add(batch)
        db.flush()
        group = UnitGroup(batch_id=batch.id, created_by=maker.id, size=1)
        db.add(group)
        db.flush()
        verifier = codes.verifier(codes.pepper(), UNIT, "ABCDE-FGHJK")
        unit = MedicineUnit(
            id=uuid.uuid4(), unit_code=UNIT, batch_id=batch.id, group_id=group.id,
            owner_id_cache=maker.organisation_id, status_cache="SOLD",
        )  # fmt: skip
        unit.data_hash = unit_hash(unit, batch, medicine, verifier)
        db.add(unit)
        db.flush()
        db.add(ScratchVerifier(unit_id=unit.id, verifier=verifier, key_version=codes.KEY_VERSION))
        self.unit_id, self.batch_id = unit.id, batch.id
        self.printed = {
            "b": batch_no, "e": expiry.isoformat(), "m": medicine.code,
            "o": "ManufacturerMSP", "u": UNIT, "v": 1,
        }  # fmt: skip
        self.organisation = {
            "mspId": "ManufacturerMSP", "role": "MANUFACTURER", "status": "APPROVED",
            "labelPublicKey": public_pem(MAKER_KEY),
        }  # fmt: skip
        self.unit = {
            "unitId": UNIT, "batchId": str(batch.id), "status": "SOLD",
            "dataHash": unit.data_hash, "expiryDate": expiry.isoformat(), "recallStatus": "NONE",
            "manufacturerMsp": "ManufacturerMSP",
        }  # fmt: skip
        self.batch = {"batchId": str(batch.id), "dataHash": batch.data_hash}
        db.commit()
        # What a test puts here is answered instead.
        self.instead = {}
        self.ledger.answer = self.answer
        self.client = browser(self.app)

    def answer(self, call):
        usual = {KEY_READ: self.organisation, UNIT_READ: self.unit, BATCH_READ: self.batch}
        return self.instead.get(call.operation, answering(usual[call.operation]))(call)

    def scan(self, label=None, **changes):
        return self.client.post(
            SCAN, json={"label": label or signed(self.printed), "device": DEVICE} | changes
        )

    def result(self, label=None) -> str:
        response = self.scan(label)
        assert response.status_code == 200, response.json()
        return response.json()["result"]

    def change(self, table, **values) -> None:
        """A direct edit in PostgreSQL."""
        self.db.rollback()
        self.db.execute(update(table).values(**values))
        self.db.commit()

    def operations(self) -> list[str]:
        return [call.operation for call in self.ledger.calls]

    def scans(self) -> list[ScanRecord]:
        self.db.rollback()
        self.db.expire_all()
        return self.db.scalars(select(ScanRecord).order_by(ScanRecord.id)).all()


@pytest.fixture
def pack(live):
    return Pack(live)


def code_of(response) -> tuple[int, str]:
    return response.status_code, response.json().get("code")


# --- The results ---


def test_a_right_label_shows_the_pack_and_asks_for_the_code(pack):
    before = datetime.now(UTC)
    response = pack.scan()
    assert response.status_code == 200
    answer = response.json()
    checked = datetime.fromisoformat(answer.pop("checkedAt"))
    assert before <= checked <= datetime.now(UTC)
    reference = answer.pop("reference")
    assert len(reference) == 8 and set(reference) <= set(codes.ALPHABET)
    assert answer == {
        "result": "READY",
        "pack": {
            "brandName": "Calmol",
            "genericName": "Paracetamol",
            "strength": "500 mg",
            "dosageForm": "tablet",
            "batchNo": "B-1",
            "manufactureDate": "2024-01-31",
            "expiryDate": "2028-01-31",
            "manufacturer": "ManufacturerMSP",
        },
        "expired": False,
        "recallRequested": False,
        "firstUsedAt": None,
        "unusualActivity": False,
    }
    (scan,) = pack.scans()
    assert (scan.unit_id, scan.submitted_code, scan.stage, scan.code_result, scan.result) == (
        pack.unit_id, UNIT, "SCAN", "NONE", "READY",
    )  # fmt: skip
    assert scan.reference == reference
    assert scan.device_hash == hashlib.sha256(f"device:{DEVICE}".encode()).hexdigest()


def test_the_regulators_gateway_is_asked_as_the_service(pack):
    pack.scan()
    assert [(call.msp_id, call.operation, call.args) for call in pack.ledger.calls] == [
        ("RegulatorMSP", KEY_READ, {"mspId": "ManufacturerMSP"}),
        ("RegulatorMSP", UNIT_READ, {"unitId": UNIT}),
        ("RegulatorMSP", BATCH_READ, {"batchId": str(pack.batch_id)}),
    ]
    for call in pack.ledger.calls:
        claims = jwt.decode(call.token, options={"verify_signature": False})
        assert (claims["sub"], claims["org"]) == ("service:verify", "RegulatorMSP")
        assert DEVICE not in call.sent


def test_a_session_changes_nothing(pack):
    """No cookie and no CSRF header are asked for, and a cookie without one does no harm."""
    pack.client.cookies.set("medishield_session", "anything")
    assert pack.result() == "READY"


NOTHING = {
    "result": "NOT_REGISTERED", "pack": None, "expired": False, "recallRequested": False,
    "firstUsedAt": None, "unusualActivity": False,
}  # fmt: skip


def nothing_known(response) -> str | None:
    """Checks the answer for a pack that is not registered and returns its reference."""
    answer = response.json()
    assert response.status_code == 200, answer
    reference = answer.pop("reference")
    del answer["checkedAt"]
    assert answer == NOTHING
    return reference


@pytest.mark.parametrize(
    "label",
    ["", "text", "a+b/.c", "é", "\u0000", "a" * 1000,
     f"{encoded(b'not json')}.{encoded(bytes(64))}"],
)  # fmt: skip
def test_text_that_is_no_label_is_not_registered_and_not_stored(pack, label):
    response = pack.client.post(SCAN, json={"label": label, "device": DEVICE})
    assert nothing_known(response) is None
    assert pack.operations() == [] and pack.scans() == []


def test_a_wrong_signature_is_not_registered_and_asks_nothing_about_the_pack(pack):
    forged = signed(pack.printed, OTHER_KEY)
    assert nothing_known(pack.scan(forged)) is None
    # The key itself had to be read once.
    assert pack.operations() == [KEY_READ]
    pack.ledger.calls.clear()
    assert nothing_known(pack.scan(forged)) is None
    payload, _ = signed(pack.printed).split(".")
    _, another = signed(pack.printed | {"b": "B-2"}).split(".")
    assert nothing_known(pack.scan(f"{payload}.{another}")) is None
    assert pack.operations() == [] and pack.scans() == []


@pytest.mark.parametrize("msp_id", ["NobodyMSP", "DistributorMSP", "RegulatorMSP"])
def test_only_a_manufacturer_of_ours_can_have_signed(pack, msp_id):
    assert nothing_known(pack.scan(signed(pack.printed | {"o": msp_id}))) is None
    assert pack.operations() == [] and pack.scans() == []


def test_a_signed_label_of_an_unknown_pack_is_stored_without_one(pack):
    unknown = "MFRGGZDFMZTWQ2LKNNWG23TPOA"
    reference = nothing_known(pack.scan(signed(pack.printed | {"u": unknown})))
    assert pack.operations() == [KEY_READ]
    (scan,) = pack.scans()
    assert (scan.unit_id, scan.submitted_code, scan.result) == (None, unknown, "NOT_REGISTERED")
    assert scan.reference == reference is not None


def test_a_pack_that_the_ledger_does_not_have_is_not_registered(pack):
    """For example one whose registration is still unsettled here."""
    pack.instead[UNIT_READ] = refusal(404, "NOT_FOUND")
    assert nothing_known(pack.scan()) is not None
    (scan,) = pack.scans()
    assert (scan.unit_id, scan.result) == (pack.unit_id, "NOT_REGISTERED")


@pytest.mark.parametrize(
    "table, values",
    [
        (Medicine, {"brand_name": "Calmol Extra"}),
        (Medicine, {"strength": "650 mg"}),
        (MedicineBatch, {"manufacture_date": date(2024, 2, 1)}),
        (ScratchVerifier, {"verifier": bytes(32)}),
    ],
)
def test_a_changed_record_does_not_match_and_is_not_shown(pack, table, values):
    pack.change(table, **values)
    answer = pack.scan().json()
    assert (answer["result"], answer["pack"]) == ("RECORD_MISMATCH", None)
    assert [scan.result for scan in pack.scans()] == ["RECORD_MISMATCH"]


def test_a_pack_without_a_verifier_does_not_match(pack):
    pack.db.execute(delete(ScratchVerifier))
    pack.db.commit()
    assert pack.result() == "RECORD_MISMATCH"


def test_a_pack_that_the_ledger_has_in_another_batch_does_not_match(pack):
    pack.unit["batchId"] = str(uuid.uuid4())
    assert pack.result() == "RECORD_MISMATCH"


@pytest.mark.parametrize("change", [{"b": "B-2"}, {"e": "2029-01-31"}, {"m": "PCM-650"}])
def test_a_label_that_says_something_else_does_not_match(pack, change):
    answer = pack.scan(signed(pack.printed | change)).json()
    assert (answer["result"], answer["pack"]) == ("RECORD_MISMATCH", None)


def test_a_label_signed_by_another_manufacturer_does_not_match(pack):
    """Its signature is right, but it is not that manufacturer's pack."""
    make_user(pack.db, "clerk@rival.medishield.example", "RivalMSP")
    rival = answering(pack.organisation | {"labelPublicKey": public_pem(OTHER_KEY)})
    pack.instead[KEY_READ] = rival
    assert pack.result(signed(pack.printed | {"o": "RivalMSP"}, OTHER_KEY)) == "RECORD_MISMATCH"


def test_printed_fields_are_compared_as_the_gateway_signs_them(live):
    """Our record may hold a letter as two code points; the label always has one."""
    pack = Pack(live, batch_no="Cafe\u0301-7")
    assert pack.result(signed(pack.printed | {"b": "Caf\u00e9-7"})) == "READY"


def test_a_recalled_pack_is_shown_as_recalled(pack):
    pack.unit["recallStatus"] = "RECALLED"
    answer = pack.scan().json()
    assert (answer["result"], answer["recallRequested"]) == ("RECALLED", False)
    assert answer["pack"]["batchNo"] == "B-1"


def test_an_open_recall_request_is_told_beside_the_result(pack):
    pack.unit["recallStatus"] = "REQUESTED"
    answer = pack.scan().json()
    assert (answer["result"], answer["recallRequested"]) == ("READY", True)


def test_a_record_that_does_not_match_comes_before_a_recall(pack):
    pack.unit["recallStatus"] = "RECALLED"
    pack.change(Medicine, brand_name="Calmol Extra")
    assert pack.result() == "RECORD_MISMATCH"


@pytest.mark.parametrize("days, expired", [(0, False), (-1, True)])
def test_the_expiry_date_itself_is_still_valid(live, days, expired):
    pack = Pack(live, expiry=today() + timedelta(days=days))
    answer = pack.scan().json()
    assert (answer["result"], answer["expired"]) == ("READY", expired)


@pytest.mark.parametrize("recall, result", [("RECALLED", "RECALLED"), ("NONE", "RECORD_MISMATCH")])
def test_expired_is_told_beside_every_other_result(live, recall, result):
    pack = Pack(live, expiry=today() - timedelta(days=1))
    pack.unit["recallStatus"] = recall
    if result == "RECORD_MISMATCH":
        pack.change(Medicine, brand_name="Calmol Extra")
    answer = pack.scan().json()
    assert (answer["result"], answer["expired"]) == (result, True)


def test_the_answer_does_not_tell_whether_the_pack_is_sold_or_used(pack):
    answers, asked = [], []
    for status in ("AT_PHARMACY", "SOLD", "REDEEMED"):
        pack.unit["status"] = status
        pack.ledger.calls.clear()
        answer = pack.scan().json()
        del answer["reference"], answer["checkedAt"]
        answers.append(answer)
        # The same questions too, so that the time does not tell it either.
        asked.append([name for name in pack.operations() if name != KEY_READ])
    assert answers[0] == answers[1] == answers[2]
    assert asked[0] == asked[1] == asked[2]


# --- The label key ---


def test_a_key_is_remembered_but_not_that_there_is_none(pack):
    key = pack.organisation["labelPublicKey"]
    pack.organisation["labelPublicKey"] = ""
    assert nothing_known(pack.scan()) is None
    pack.organisation["labelPublicKey"] = key
    assert [pack.result(), pack.result()] == ["READY", "READY"]
    assert pack.operations().count(KEY_READ) == 2


def test_a_manufacturer_that_the_ledger_does_not_have_has_signed_nothing(pack):
    pack.instead[KEY_READ] = refusal(404, "NOT_FOUND")
    assert nothing_known(pack.scan()) is None


# --- No result ---

UNUSABLE = [
    stopped,
    refusal(503, "LEDGER_UNAVAILABLE"),
    refusal(403, "ORG_NOT_APPROVED"),
    refusal(401, "INVALID_TOKEN"),
    lambda call: httpx.Response(200, text="not json"),
    *(answering(result) for result in (None, [], "text", {})),
]


@pytest.mark.parametrize("operation", [KEY_READ, UNIT_READ, BATCH_READ])
@pytest.mark.parametrize("answer", UNUSABLE)
def test_without_a_usable_answer_of_the_ledger_there_is_no_result(pack, operation, answer):
    pack.instead[operation] = answer
    response = pack.scan()
    assert code_of(response) == NO_RESULT
    assert "contract says" not in response.text
    assert pack.scans() == []


@pytest.mark.parametrize(
    "field, value",
    [("batchId", None), ("dataHash", 1), ("status", "LOST"), ("expiryDate", "soon"),
     ("expiryDate", None), ("recallStatus", "MAYBE"), ("recallStatus", [])],
)  # fmt: skip
def test_an_unusable_field_of_the_pack_is_no_result(pack, field, value):
    pack.unit[field] = value
    assert code_of(pack.scan()) == NO_RESULT


@pytest.mark.parametrize("key", [None, 7, "text", public_pem(OTHER_CURVE)])
def test_an_unusable_key_is_no_result_and_not_remembered(pack, key):
    right = pack.organisation["labelPublicKey"]
    pack.organisation["labelPublicKey"] = key
    assert code_of(pack.scan()) == NO_RESULT
    pack.organisation["labelPublicKey"] = right
    assert pack.result() == "READY"


def test_no_connection_is_held_while_the_ledger_is_read(pack):
    held = []
    pack.db.rollback()

    def look(call):
        held.append(get_engine().pool.checkedout())
        return pack.answer(call)

    pack.ledger.answer = look
    assert pack.result() == "READY"
    assert held == [0, 0, 0]


# --- Storing the check ---


def test_a_taken_reference_is_replaced(pack, monkeypatch):
    drawn = iter(["AAAAAAAA", "AAAAAAAA", "AAAAAAAA", "BBBBBBBB"])
    monkeypatch.setattr(verification, "new_reference", lambda: next(drawn))
    assert [pack.scan().json()["reference"] for _ in range(2)] == ["AAAAAAAA", "BBBBBBBB"]
    assert [scan.reference for scan in pack.scans()] == ["AAAAAAAA", "BBBBBBBB"]


def test_a_pack_that_is_removed_meanwhile_leaves_a_scan_without_one(pack, engine):
    """The registration was refused, and settling it removes the pack while the ledger is read."""

    def remove_and_answer(call):
        with Session(engine) as session:
            session.execute(delete(ScratchVerifier))
            session.execute(delete(MedicineUnit))
            session.commit()
        return refusal(404, "NOT_FOUND")(call)

    pack.instead[UNIT_READ] = remove_and_answer
    reference = nothing_known(pack.scan())
    (scan,) = pack.scans()
    assert (scan.unit_id, scan.submitted_code, scan.reference) == (None, UNIT, reference)


def lost(*args, **kwargs):
    raise OperationalError("INSERT", {"unit": UNIT}, psycopg.OperationalError("lost"))


def test_a_database_that_fails_before_the_result_is_known_gives_none(pack, monkeypatch):
    monkeypatch.setattr(verification.units, "find_record", lost)
    assert code_of(pack.scan()) == (503, "DATABASE_UNAVAILABLE")


@pytest.fixture
def broken_insert(pack, engine):
    """Lets the database itself fail each insert of a scan with this statement."""

    def fail_with(statement):
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE FUNCTION fail_scan() RETURNS trigger LANGUAGE plpgsql AS"
                f" $$ BEGIN {statement}; RETURN NEW; END $$"
            )
            connection.exec_driver_sql(
                "CREATE TRIGGER fail_scan BEFORE INSERT ON scan_records"
                " FOR EACH ROW EXECUTE FUNCTION fail_scan()"
            )

    yield fail_with
    pack.db.rollback()  # its open transaction would keep the table from being changed
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP FUNCTION IF EXISTS fail_scan CASCADE")


def told_without_a_reference(pack, caplog, state) -> None:
    pack.unit["recallStatus"] = "RECALLED"
    response = pack.scan()
    assert response.status_code == 200, response.json()
    answer = response.json()
    assert (answer["result"], answer["reference"]) == ("RECALLED", None)
    assert answer["pack"]["batchNo"] == "B-1"
    (line,) = [each for each in caplog.records if each.levelno >= logging.ERROR]
    assert line.getMessage().endswith(f"({state})") and line.exc_info is None
    assert UNIT not in caplog.text and DEVICE not in caplog.text


@pytest.mark.parametrize("state", ["53100", "25006", "55P03", "23514"])
def test_the_buyer_is_told_the_result_even_if_it_cannot_be_stored(
    pack, broken_insert, caplog, state
):
    broken_insert(f"RAISE USING ERRCODE = '{state}', MESSAGE = NEW.submitted_code")
    told_without_a_reference(pack, caplog, state)
    assert pack.scans() == []


def test_a_connection_lost_while_storing_does_not_change_the_answer(pack, broken_insert, caplog):
    broken_insert("PERFORM pg_terminate_backend(pg_backend_pid())")
    told_without_a_reference(pack, caplog, "57P01")
    assert pack.scans() == []


def test_a_rollback_that_fails_too_does_not_change_the_answer(pack, monkeypatch, caplog):
    def lost_for_good(*args, **kwargs):
        monkeypatch.setattr(Session, "rollback", lost)
        lost()

    pack.db.rollback()
    monkeypatch.setattr(verification, "store", lost_for_good)
    told_without_a_reference(pack, caplog, "no SQLSTATE")


def test_store_itself_raises(pack, broken_insert):
    """For a caller that must not go on without the record."""
    broken_insert("RAISE EXCEPTION 'full' USING ERRCODE = '53100'")
    check = verification.LabelCheck("READY", unit_code=UNIT, unit_id=pack.unit_id)
    with pytest.raises(OperationalError):
        verification.store(pack.db, check, DEVICE, stage="SCAN", code_result="NONE", result="READY")


# --- What is sent ---


@pytest.mark.parametrize(
    "body",
    [
        {"label": "x"},
        {"device": DEVICE},
        {"label": "x", "device": DEVICE, "code": "ABCDE-FGHJK"},
        {"label": "a" * 1001, "device": DEVICE},
        {"label": None, "device": DEVICE},
        {"label": 7, "device": DEVICE},
        {"label": "x", "device": DEVICE[:-1]},
        {"label": "x", "device": DEVICE + "A"},
        {"label": "x", "device": DEVICE[:-1] + "="},
        {"label": "x", "device": DEVICE[:-1] + "+"},
        {"label": "x", "device": DEVICE + "\n"},
        {"label": "x", "device": DEVICE[:-1] + "é"},
        {"label": "x", "device": None},
        [],
        "text",
    ],
)
def test_a_wrong_body_is_refused_without_quoting_it(pack, body):
    response = pack.client.post(SCAN, json=body)
    assert response.status_code == 400
    assert response.json() == {"code": "INVALID_INPUT", "message": "the request is not valid"}
    assert pack.operations() == [] and pack.scans() == []


def test_half_a_character_pair_is_no_server_error(pack):
    content = json.dumps({"label": "\ud800", "device": DEVICE})
    response = pack.client.post(SCAN, content=content, headers={"Content-Type": "application/json"})
    assert code_of(response) == (400, "INVALID_INPUT")


def test_the_device_secret_is_neither_kept_nor_logged(pack, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    pack.result()
    pack.scan(signed(pack.printed, OTHER_KEY))
    pack.scan(more="field")
    pack.instead[UNIT_READ] = stopped
    pack.scan()
    pack.db.rollback()
    stored = pack.db.scalar(select(func.string_agg(text("scan_records::text"), text("' '")))
                            .select_from(ScanRecord))  # fmt: skip
    assert UNIT in stored
    printed = caplog.text + "".join(capfd.readouterr())
    assert "gateway of RegulatorMSP not reached" in caplog.text
    for place in (stored, printed):
        assert DEVICE not in place
    assert UNIT not in printed


def test_the_manufacturers_name_is_shown(pack):
    role = select(Role.id).where(Role.name == "MANUFACTURER").scalar_subquery()
    pack.db.execute(update(Organisation).where(Organisation.role_id == role).values(name="Himal"))
    pack.db.commit()
    assert pack.scan().json()["pack"]["manufacturer"] == "Himal"
