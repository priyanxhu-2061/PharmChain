"""The integrity hash kept on the ledger (design section 7). docs/hash-vectors.json fixes it
for every implementation."""

import hashlib
import json
import unicodedata
import uuid

from app.models import Medicine, MedicineBatch, MedicineUnit


def integrity_hash(record: dict[str, str]) -> str:
    """SHA-256, as lower-case hex, of the record written as one canonical JSON text."""
    # Only text: languages write numbers and dates differently, which would change the hash.
    if not all(isinstance(value, str) for value in record.values()):
        raise TypeError("every value must be a string")
    # The same letter can be typed as one code point or as two; NFC makes them one.
    normalised = {key: unicodedata.normalize("NFC", value) for key, value in record.items()}
    # Sorted keys, no extra spaces, and non-ASCII letters written as they are.
    canonical = json.dumps(normalised, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def batch_hash(batch: MedicineBatch, medicine: Medicine, manufacturer_msp: str) -> str:
    # A new row gets its ID only when it is saved, and "None" would be hashed without complaint.
    if batch.id is None:
        raise ValueError("give the batch its ID before hashing it")
    return integrity_hash(
        {
            "batchId": str(batch.id),
            "manufacturerMsp": manufacturer_msp,
            "medicineCode": medicine.code,
            "brandName": medicine.brand_name,
            "genericName": medicine.generic_name,
            "strength": medicine.strength,
            "dosageForm": medicine.dosage_form,
            "batchNo": batch.batch_no,
            "manufactureDate": batch.manufacture_date.isoformat(),
            "expiryDate": batch.expiry_date.isoformat(),
        }
    )


def unit_hash(unit: MedicineUnit, batch: MedicineBatch, medicine: Medicine, verifier: bytes) -> str:
    # The verifier is covered, so that exchanging one in PostgreSQL is noticed.
    return integrity_hash(
        {
            "unitId": unit.unit_code,
            "medicineCode": medicine.code,
            "batchNo": batch.batch_no,
            "manufactureDate": batch.manufacture_date.isoformat(),
            "expiryDate": batch.expiry_date.isoformat(),
            "scratchVerifier": verifier.hex(),
        }
    )


def shipment_reason_hash(shipment_id: uuid.UUID, reason: str) -> str:
    """What the ledger keeps of why a shipment was rejected or cancelled."""
    return integrity_hash({"shipmentId": str(shipment_id), "reason": reason})


def recall_reason_hash(recall_id: uuid.UUID, reason: str) -> str:
    """What the ledger keeps of why a recall was asked for, or why the request was rejected."""
    return integrity_hash({"recallId": str(recall_id), "reason": reason})
