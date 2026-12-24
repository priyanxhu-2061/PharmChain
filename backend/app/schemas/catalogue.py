"""Medicines and batches as they are sent and shown."""

import re
import unicodedata
import uuid
from datetime import date
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, StringConstraints, model_validator

from app.schemas.auth import Input, Output

# Unicode categories: Cc control, Cs half a character pair, Cf invisible formatting, Zl and Zp
# line and paragraph separators. PostgreSQL cannot store a zero byte, and an invisible character
# makes two values look the same.
NOT_IN_A_CODE = {"Cc", "Cs", "Cf", "Zl", "Zp"}
# The zero-width non-joiner and joiner: Devanagari chooses the form of a letter with them.
JOINERS = {"\u200c", "\u200d"}


def a_code(value: object) -> object:
    # Runs before the trimming, which would quietly drop a separator at either end.
    if isinstance(value, str) and any(unicodedata.category(c) in NOT_IN_A_CODE for c in value):
        raise ValueError("characters that cannot be seen")
    return value


def a_name(value: str) -> str:
    for character in value:
        category = unicodedata.category(character)
        if category in ("Cc", "Cs") or (category == "Cf" and character not in JOINERS):
            raise ValueError("characters that cannot be seen")
    # Not only spaces (Z) and characters that show nothing (C).
    if all(unicodedata.category(character)[0] in "ZC" for character in value):
        raise ValueError("nothing to see")
    return value


def written_out(value: object) -> object:
    # Only "2027-01-31": a number would be read as seconds since 1970.
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("a date is written as YYYY-MM-DD")
    return value


def text(length: int, check: BeforeValidator | AfterValidator):
    """Trimmed, not empty, and no longer than its column."""
    limits = StringConstraints(strip_whitespace=True, min_length=1, max_length=length)
    return Annotated[str, limits, check]


Code = text(64, BeforeValidator(a_code))


Day = Annotated[date, BeforeValidator(written_out)]


class MedicineCreate(Input):
    # No manufacturer: it is always the user's own organisation.
    code: Code
    brand_name: text(200, AfterValidator(a_name))
    generic_name: text(200, AfterValidator(a_name))
    strength: text(64, AfterValidator(a_name))
    dosage_form: text(64, AfterValidator(a_name))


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
    batch_no: Code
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
    # Of the medicine, so that a list needs no second request for each row.
    manufacturer_msp: str
    medicine_code: str
    brand_name: str
    batch_no: str
    manufacture_date: date
    expiry_date: date
    data_hash: str
    # Of its transaction: PENDING or COMMITTED.
    status: str
    tx_id: str | None
    # NONE, REQUESTED or RECALLED, from the recalls (services/recalls.py).
    recall_status: str
    # Whether a ledger write holds the batch: its registration, or one about its recall.
    pending: bool
