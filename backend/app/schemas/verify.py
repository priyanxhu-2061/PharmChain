"""What a buyer's check takes and tells. Anyone can ask, without an account."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import ConfigDict, Field

from app.core.labels import MAX_LENGTH
from app.schemas.auth import Input, Output

# READY: the label is right, and the page asks for the scratch code.
CheckResult = Literal["NOT_REGISTERED", "RECORD_MISMATCH", "RECALLED", "READY"]


class ScanRequest(Input):
    # Neither value may be quoted in an error, nor shown when the object is printed.
    model_config = ConfigDict(hide_input_in_errors=True)

    # The text after "#" in the QR code.
    label: Annotated[str, Field(max_length=MAX_LENGTH, repr=False)]
    # A secret of 32 random bytes in base64url, which the browser made. Only its hash is kept.
    device: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$", repr=False)]


class PackOut(Output):
    """Our record of the pack, once it is known to be the one on the ledger."""

    brand_name: str
    generic_name: str
    strength: str
    dosage_form: str
    batch_no: str
    manufacture_date: date
    expiry_date: date
    # The organisation's name.
    manufacturer: str


class CheckOut(Output):
    """The answer to a check. Whether a pack is sold or used is not told for its label alone:
    who copies QR codes could otherwise find out which packs are worth copying."""

    result: CheckResult
    # None if the pack is not registered, or if our record of it cannot be trusted.
    pack: PackOut | None
    # By today's date in UTC. The expiry date itself is still valid.
    expired: bool
    # A recall of the batch was asked for and is not decided.
    recall_requested: bool
    # For the buyer to quote. None if the check is not stored: no manufacturer signed the label,
    # or the database failed once the result was known.
    reference: str | None
    # The server's time.
    checked_at: datetime
    # When the scratch code was first used, where the result says that it was.
    first_used_at: datetime | None
