"""Units as they are asked for, and their labels as they are returned once."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import ConfigDict, Field

from app.schemas.auth import Input, Output

# A unit's states on the ledger (chaincode/src/model.ts).
UnitStatus = Literal[
    "REGISTERED", "IN_TRANSIT", "AT_DISTRIBUTOR", "AT_PHARMACY", "SOLD", "REDEEMED"
]


class UnitsCreate(Input):
    # The most that the contract and the gateway take at once. strict: not "3", 3.0 or true.
    count: Annotated[int, Field(ge=1, le=100, strict=True)]


class LabelOut(Output):
    # Pydantic's errors would otherwise quote the value.
    model_config = ConfigDict(hide_input_in_errors=True)

    unit_code: str
    qr_text: str
    # Left out when the object is printed. No other object of ours holds a scratch code.
    scratch_code: str = Field(repr=False)


class UnitGroupOut(Output):
    group_id: uuid.UUID
    # Of its transaction: PENDING or COMMITTED.
    status: str
    tx_id: str | None
    unit_codes: list[str]
    # In the order of unit_codes. None when a key is repeated: the codes are not kept.
    labels: list[LabelOut] | None
    # Why there are no labels, or why they may not be used yet. None when neither applies.
    message: str | None = None


class UnitOut(Output):
    """A pack in stock, as our copy has it."""

    unit_code: str
    batch_id: uuid.UUID
    medicine_code: str
    brand_name: str
    batch_no: str
    expiry_date: date
    # Who holds it. The regulator sees the packs of every organisation.
    owner_msp: str
    status: str
    # A ledger write about this pack is not settled yet.
    pending: bool
    # When status last followed a committed change. None until the pack is on the ledger.
    synced_at: datetime | None
    # A recall of its batch is in force, as our copy has it.
    recalled: bool


class HistoryEntryOut(Output):
    """One version of a pack on the ledger."""

    tx_id: str
    # Claimed by the client that submitted the transaction. No peer checks it, so it is not
    # proof of when anything happened.
    timestamp: datetime
    owner_msp: str
    status: str
    # The shipment that the pack was in, while it was in transit.
    shipment_id: str | None


class HistoryOut(Output):
    unit_code: str
    # Whether our record of the pack and of its batch still has the ledger's hashes. None when
    # the ledger did not give all that is needed to compare.
    record_matches: bool | None
    # Oldest first.
    entries: list[HistoryEntryOut]
