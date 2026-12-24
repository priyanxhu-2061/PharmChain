import json
import uuid

import pytest
from conftest import browser, log_in, make_user
from sqlalchemy import select

from app.core.hashing import integrity_hash
from app.models import AuditLog, Medicine, MedicineBatch

MAKER = "clerk@manufacturer.medishield.example"
MEDICINES = "/api/v1/medicines"
NEW = {
    "code": "PCM-500",
    "brandName": "Calmol",
    "genericName": "Paracetamol",
    "strength": "500 mg",
    "dosageForm": "tablet",
}
OTHERS = [
    ("RegulatorMSP", "REGULATOR"),
    ("DistributorMSP", "DISTRIBUTOR"),
    ("PharmacyMSP", "PHARMACY"),
]


@pytest.fixture
def maker(client, db, ledger):
    make_user(db, MAKER)
    log_in(client, MAKER)
    return client


def test_manufacturer_creates(maker, db):
    response = maker.post(MEDICINES, json=NEW)
    assert response.status_code == 201
    body = response.json()
    stored = db.scalars(select(Medicine)).one()
    assert body == NEW | {"id": str(stored.id), "manufacturerMsp": "ManufacturerMSP"}
    assert (stored.code, stored.brand_name, stored.dosage_form) == ("PCM-500", "Calmol", "tablet")
    log = db.scalars(select(AuditLog)).one()
    assert (log.action, log.entity_type, log.entity_id) == (
        "medicine.create", "medicine", str(stored.id),
    )  # fmt: skip


@pytest.mark.parametrize("msp_id, role", OTHERS)
def test_other_roles_read_but_cannot_create(maker, app, db, msp_id, role):
    maker.post(MEDICINES, json=NEW)
    make_user(db, "other@medishield.example", msp_id, role)
    other = browser(app)
    log_in(other, "other@medishield.example")
    assert [each["code"] for each in other.get(MEDICINES).json()] == ["PCM-500"]
    response = other.post(MEDICINES, json=NEW | {"code": "OTHER"})
    assert (response.status_code, response.json()["code"]) == (403, "FORBIDDEN")
    assert db.scalars(select(Medicine.code)).all() == ["PCM-500"]


def test_medicines_need_a_session(client):
    assert client.get(MEDICINES).status_code == 401


def test_the_same_code_twice_gives_409(maker, db):
    assert maker.post(MEDICINES, json=NEW).status_code == 201
    response = maker.post(MEDICINES, json=NEW | {"brandName": "Another"})
    assert (response.status_code, response.json()["code"]) == (409, "ALREADY_USED")
    assert db.scalars(select(Medicine.brand_name)).all() == ["Calmol"]


@pytest.mark.parametrize(
    "change",
    [
        {"manufacturerId": "11111111-1111-1111-1111-111111111111"},
        {"manufacturerMsp": "PharmacyMSP"},
        {"code": ""},
        {"code": "   "},
        {"code": "x" * 65},
        {"brandName": "x" * 201},
        {"strength": 500},
        # PostgreSQL cannot store a zero byte.
        {"dosageForm": "tab\u0000let"},
        {"dosageForm": "tab\nlet"},
    ],
)
def test_a_medicine_that_is_not_valid_is_refused(maker, db, change):
    response = maker.post(MEDICINES, json=NEW | change)
    assert (response.status_code, response.json()["code"]) == (400, "INVALID_INPUT")
    assert db.scalars(select(Medicine)).all() == []


def test_the_list_comes_in_pages(maker):
    for code in ["C", "A", "B"]:
        maker.post(MEDICINES, json=NEW | {"code": code})

    def codes(query: str) -> list[str]:
        return [each["code"] for each in maker.get(MEDICINES + query).json()]

    assert codes("") == ["A", "B", "C"]
    assert codes("?limit=2") == ["A", "B"]
    assert codes("?limit=2&offset=2") == ["C"]
    for query in ["?limit=0", "?limit=101", "?offset=-1", "?offset=99999999999999999999"]:
        assert maker.get(MEDICINES + query).status_code == 400


def test_a_name_with_joiners_is_kept_and_hashed_as_it_is(maker, db, ledger):
    # Devanagari uses the zero-width joiner and non-joiner to choose the form of a letter.
    name = "\u0915\u094d\u200d\u0937 \u0915\u094d\u200c\u0937"
    created = maker.post(MEDICINES, json=NEW | {"brandName": name})
    assert created.status_code == 201 and created.json()["brandName"] == name
    batch = maker.post(
        "/api/v1/batches",
        json={
            "medicineId": created.json()["id"],
            "batchNo": "B-1",
            "manufactureDate": "2026-01-31",
            "expiryDate": "2028-01-31",
        },
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert batch.status_code == 201
    expected = integrity_hash(
        {
            "batchId": batch.json()["id"],
            "manufacturerMsp": "ManufacturerMSP",
            "medicineCode": "PCM-500",
            "brandName": name,
            "genericName": "Paracetamol",
            "strength": "500 mg",
            "dosageForm": "tablet",
            "batchNo": "B-1",
            "manufactureDate": "2026-01-31",
            "expiryDate": "2028-01-31",
        }
    )
    (call,) = ledger.calls
    assert call.args["dataHash"] == expected == batch.json()["dataHash"]


def send(client, url: str, payload: dict, **headers):
    # ensure_ascii writes half a character pair as an escape; the client cannot encode it.
    return client.post(
        url,
        content=json.dumps(payload),
        headers={"content-type": "application/json"} | headers,
    )


# Zero-width space, right-to-left override, byte order mark, soft hyphen, half a character pair.
INVISIBLE = ["\u200b", "\u202e", "\ufeff", "\u00ad", "\ud800"]
NAMES = ["brandName", "genericName", "strength", "dosageForm"]


@pytest.mark.parametrize("field", NAMES)
@pytest.mark.parametrize("value", [*(f"Cal{c}mol" for c in INVISIBLE), "\u200d", "\u200c \u200d"])
def test_a_name_refuses_what_cannot_be_seen(maker, db, field, value):
    response = send(maker, MEDICINES, NEW | {field: value})
    assert (response.status_code, response.json()["code"]) == (400, "INVALID_INPUT")
    assert db.scalars(select(Medicine)).all() == []


# A code or a batch number has no use for joiners or line separators either.
@pytest.mark.parametrize("character", [*INVISIBLE, "\u200c", "\u200d", "\u2028", "\u2029"])
def test_a_code_and_a_batch_number_refuse_every_invisible_character(maker, db, ledger, character):
    response = send(maker, MEDICINES, NEW | {"code": f"PCM{character}-500"})
    assert response.status_code == 400 and db.scalars(select(Medicine)).all() == []
    medicine_id = maker.post(MEDICINES, json=NEW).json()["id"]
    response = send(
        maker,
        "/api/v1/batches",
        {
            "medicineId": medicine_id,
            # At the end, where it looks exactly like "B-1".
            "batchNo": f"B-1{character}",
            "manufactureDate": "2026-01-31",
            "expiryDate": "2028-01-31",
        },
        **{"Idempotency-Key": str(uuid.uuid4())},
    )
    assert (response.status_code, response.json()["code"]) == (400, "INVALID_INPUT")
    assert db.scalars(select(MedicineBatch)).all() == [] and ledger.calls == []
