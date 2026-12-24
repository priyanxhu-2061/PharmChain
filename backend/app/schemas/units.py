"""Units as they are asked for, and their labels as they are returned once."""

import uuid
from typing import Annotated

from pydantic import ConfigDict, Field

from app.schemas.auth import Input, Output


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
