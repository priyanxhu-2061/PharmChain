"""Organisations, with the status that only the ledger holds."""

import uuid

from app.schemas.auth import Output


class OrganisationOut(Output):
    id: uuid.UUID
    name: str
    msp_id: str
    role: str
    # Read from the ledger each time. None if it has no record or cannot be reached.
    ledger_status: str | None


class StatusChangeOut(Output):
    organisation_id: uuid.UUID
    # Of the transaction: COMMITTED or PENDING.
    status: str
    tx_id: str | None
