"""Shipments as they are asked for and shown."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, Field, model_validator

from app.schemas.auth import Input, Output
from app.schemas.catalogue import Code, a_name, text


def line_feeds(value: object) -> object:
    if isinstance(value, str):
        return value.replace("\r\n", "\n").replace("\r", "\n")
    return value


def a_remark(value: str) -> str:
    a_name(value.replace("\n", " "))  # line breaks are the one control character allowed
    return value


# A note or a reason. Line breaks become line feeds first, so that the length, the stored text
# and the hash on the ledger are all of the same text.
Remark = Annotated[text(500, AfterValidator(a_remark)), BeforeValidator(line_feeds)]


class ShipmentCreate(Input):
    # No sender: it is always the user's own organisation.
    to_msp: Code
    # The most that the contract takes at once.
    unit_codes: Annotated[list[Code], Field(min_length=1, max_length=100)]
    note: Remark | None = None

    @model_validator(mode="after")
    def no_unit_twice(self):
        if len(set(self.unit_codes)) != len(self.unit_codes):
            raise ValueError("a unit is listed twice")
        return self


class Reason(Input):
    """Why a shipment is rejected or cancelled, or a request for a recall is rejected."""

    reason: Remark


class ShipmentBase(Output):
    id: uuid.UUID
    from_msp: str
    to_msp: str
    # OPEN, ACCEPTED, REJECTED or CANCELLED, as the ledger had it when last settled.
    status: str
    # Whether a ledger write about this shipment is not settled yet.
    pending: bool


class ShipmentChangeOut(ShipmentBase):
    """The answer to a write."""

    tx_id: str | None
    unit_codes: list[str]


class ShipmentOut(ShipmentBase):
    note: str | None
    # While pending, the reason that was sent and is not yet on the ledger.
    decision_reason: str | None
    created_at: datetime
    decided_at: datetime | None


class ShipmentDetailOut(ShipmentOut):
    unit_codes: list[str]
