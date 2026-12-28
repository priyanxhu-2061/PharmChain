"""What a buyer's check takes and tells. Anyone can ask, without an account."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import ConfigDict, Field

from app.core.labels import MAX_LENGTH
from app.schemas.auth import Input, Output

# In order of precedence. READY: the label is right, and the page asks for the scratch code.
# WAITING: not known yet, so neither a pass nor a failure.
CheckResult = Literal[
    "NOT_REGISTERED", "RECORD_MISMATCH", "RECALLED", "READY",
    "TRY_LATER", "WRONG_CODE", "NO_SALE", "ALREADY_CHECKED", "ALREADY_USED", "WAITING", "PASSED",
]  # fmt: skip


class ScanRequest(Input):
    # Neither value may be quoted in an error, nor shown when the object is printed.
    model_config = ConfigDict(hide_input_in_errors=True)

    # The text after "#" in the QR code.
    label: Annotated[str, Field(max_length=MAX_LENGTH, repr=False)]
    # A secret of 32 random bytes in base64url, which the browser made. Only its hash is kept.
    device: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$", repr=False)]


class RedeemRequest(ScanRequest):
    # As it was typed. The service checks its form, so that a slip has an answer of its own.
    code: Annotated[str, Field(repr=False)]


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
    """The answer to a check. Whether a pack is sold or used is told only after the right scratch
    code: who copies QR codes could otherwise find out which packs are worth copying."""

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
    # When the scratch code was first used, with ALREADY_CHECKED and ALREADY_USED only. None with
    # ALREADY_USED if the ledger alone knows of the use.
    first_used_at: datetime | None
    # With PASSED only: other checks before the use, or an earlier case, give reason to look at the
    # pack. What exactly is never told, because it would teach somebody who copies packs.
    unusual_activity: bool


class LabelMaker(Output):
    msp_id: str
    name: str
    # PEM, from the ledger.
    label_public_key: str


class RecalledBatch(Output):
    """A batch as its labels name it."""

    msp_id: str
    medicine_code: str
    batch_no: str


class OfflineBundle(Output):
    """What a phone keeps, to check a label when it has no connection."""

    # The server's time, just before the lists were read.
    generated_at: datetime
    manufacturers: list[LabelMaker]
    recalled_batches: list[RecalledBatch]
