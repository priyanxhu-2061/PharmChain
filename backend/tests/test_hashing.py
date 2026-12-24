"""The integrity hash. The vectors in docs/ are shared with other implementations."""

import hashlib
import json
import uuid
from datetime import date
from pathlib import Path

import pytest

from app.core.hashing import (
    batch_hash,
    integrity_hash,
    recall_reason_hash,
    shipment_reason_hash,
    unit_hash,
)
from app.models import Medicine, MedicineBatch, MedicineUnit

VECTORS_FILE = Path(__file__).parents[2] / "docs" / "hash-vectors.json"
VECTORS = json.loads(VECTORS_FILE.read_text(encoding="utf-8"))


@pytest.mark.parametrize("vector", VECTORS, ids=[v["name"] for v in VECTORS])
def test_matches_the_shared_vectors(vector):
    # The first line checks the file itself, the second checks our function.
    assert hashlib.sha256(vector["canonical"].encode()).hexdigest() == vector["sha256"]
    assert integrity_hash(vector["record"]) == vector["sha256"]


def test_key_order_does_not_matter():
    record = VECTORS[0]["record"]
    assert integrity_hash(dict(reversed(record.items()))) == integrity_hash(record)


def test_composed_and_decomposed_unicode_give_one_hash():
    assert integrity_hash({"name": "Caf\u00e9"}) == integrity_hash({"name": "Cafe\u0301"})


@pytest.mark.parametrize("value", [1, 1.5, True, None, date(2026, 1, 1), ["a"], {"a": "b"}, b"a"])
def test_refuses_values_that_are_not_strings(value):
    with pytest.raises(TypeError):
        integrity_hash({"field": value})


def batch_and_medicine() -> tuple[MedicineBatch, Medicine]:
    vector = VECTORS[0]["record"]
    medicine = Medicine(
        code=vector["medicineCode"],
        brand_name=vector["brandName"],
        generic_name=vector["genericName"],
        strength=vector["strength"],
        dosage_form=vector["dosageForm"],
    )
    batch = MedicineBatch(
        id=uuid.UUID(vector["batchId"]),
        batch_no=vector["batchNo"],
        manufacture_date=date.fromisoformat(vector["manufactureDate"]),
        expiry_date=date.fromisoformat(vector["expiryDate"]),
    )
    return batch, medicine


def test_batch_hash_covers_exactly_the_listed_fields():
    batch, medicine = batch_and_medicine()
    assert batch_hash(batch, medicine, "ManufacturerMSP") == VECTORS[0]["sha256"]


def test_batch_hash_refuses_a_batch_without_an_id():
    batch, medicine = batch_and_medicine()
    batch.id = None
    with pytest.raises(ValueError):
        batch_hash(batch, medicine, "ManufacturerMSP")


def test_unit_hash_covers_exactly_the_listed_fields():
    vector = next(v for v in VECTORS if v["name"].startswith("unit, plain"))
    # The same batch as the first vector, which is why no other of its fields may count.
    batch, medicine = batch_and_medicine()
    unit = MedicineUnit(unit_code=vector["record"]["unitId"])
    verifier = bytes.fromhex(vector["record"]["scratchVerifier"])
    assert unit_hash(unit, batch, medicine, verifier) == vector["sha256"]


def test_shipment_reason_hash_covers_exactly_the_listed_fields():
    vector = next(v for v in VECTORS if v["name"] == "shipment reason")
    record = vector["record"]
    given = shipment_reason_hash(uuid.UUID(record["shipmentId"]), record["reason"])
    assert given == vector["sha256"]


def test_recall_reason_hash_covers_exactly_the_listed_fields():
    vector = next(v for v in VECTORS if v["name"] == "recall reason")
    record = vector["record"]
    given = recall_reason_hash(uuid.UUID(record["recallId"]), record["reason"])
    assert given == vector["sha256"]
