"""What the outcome of each contract function changes in PostgreSQL.

One definition, used by ledger.settle() for the request and for the reconcile command alike.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models import BlockchainTransaction, MedicineBatch

REGISTER_BATCH = "RegisterMedicineBatch"

Change = Callable[[Session, BlockchainTransaction], None]


@dataclass(frozen=True)
class Effect:
    """One of the two runs, once, in the database transaction that settles the row. It must not
    commit. An exception undoes everything and leaves the row PENDING. Rows locked with
    ledger.take() still name the transaction while it runs; they are released after it."""

    on_committed: Change
    on_failed: Change


def nothing(session: Session, row: BlockchainTransaction) -> None:
    pass


def remove_batch(session: Session, row: BlockchainTransaction) -> None:
    # A batch that is not on the ledger goes, so that its number can be used again.
    session.execute(delete(MedicineBatch).where(MedicineBatch.id == uuid.UUID(row.entity_id)))


# A function that is not here cannot be submitted.
EFFECTS: dict[str, Effect] = {
    REGISTER_BATCH: Effect(on_committed=nothing, on_failed=remove_batch),
    # The status of an organisation lives only on the ledger.
    "ApproveOrganisation": Effect(nothing, nothing),
    "SuspendOrganisation": Effect(nothing, nothing),
}
