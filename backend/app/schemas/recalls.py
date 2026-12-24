"""Recalls as they are asked for and shown."""

import uuid
from datetime import datetime

from app.schemas.auth import Input, Output
from app.schemas.shipments import Remark


class RecallCreate(Input):
    # Nobody is named: the request is always the user's own organisation's.
    batch_id: uuid.UUID
    reason: Remark


class RecallBase(Output):
    id: uuid.UUID
    batch_id: uuid.UUID
    # The MSP ID of who asked for it.
    requested_by: str
    # OPEN, APPROVED or REJECTED, as the ledger had it when last settled.
    status: str
    # Whether a ledger write about this recall is not settled yet.
    pending: bool


class RecallChangeOut(RecallBase):
    """The answer to a write."""

    tx_id: str | None


class RecallOut(RecallBase):
    medicine_code: str
    brand_name: str
    batch_no: str
    reason: str
    # Of a rejection only. While pending, the reason that was sent and is not yet on the ledger.
    decision_reason: str | None
    requested_at: datetime
    decided_at: datetime | None
