"""Medicines and batches as they are sent and shown."""

import re
import unicodedata
import uuid
from datetime import date
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, StringConstraints, model_validator

from app.schemas.auth import Input, Output


def storable(value: str) -> str:
    # Refuses control characters (PostgreSQL cannot store a zero byte) and half a character
    # pair. Nothing else: Devanagari needs the zero-width joiner and non-joiner.
    if any(unicodedata.category(character) in ("Cc", "Cs") for character in value):
        raise ValueError("control characters")
    return value


def written_out(value: object) -> object:
    # Only "2027-01-31": a number would be read as seconds since 1970.
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("a date is written as YYYY-MM-DD")
    return value


def text(length: int):
    """Trimmed, not empty, and no longer than its column."""
    limits = StringConstraints(strip_whitespace=True, min_length=1, max_length=length)
    return Annotated[str, limits, AfterValidator(storable)]


Day = Annotated[date, BeforeValidator(written_out)]


class MedicineCreate(Input):
    # No manufacturer: it is always the user's own organisation.
    code: text(64)
    brand_name: text(200)
    generic_name: text(200)
    strength: text(64)
    dosage_form: text(64)


class MedicineOut(Output):
    id: uuid.UUID
    manufacturer_msp: str
    code: str
    brand_name: str
    generic_name: str
    strength: str
    dosage_form: str


class BatchCreate(Input):
    medicine_id: uuid.UUID
    batch_no: text(64)
    manufacture_date: Day
    expiry_date: Day

    # The database has the same rule, but breaking it there would count as our fault.
    @model_validator(mode="after")
    def expires_after_it_was_made(self):
        if self.expiry_date <= self.manufacture_date:
            raise ValueError("the expiry date must be after the manufacture date")
        return self


class BatchOut(Output):
    id: uuid.UUID
    medicine_id: uuid.UUID
    batch_no: str
    manufacture_date: date
    expiry_date: date
    data_hash: str
    # Of its transaction: PENDING or COMMITTED.
    status: str
    tx_id: str | None
