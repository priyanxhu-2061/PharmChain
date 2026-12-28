"""What the outcome of each contract function changes in PostgreSQL.

One definition, used by ledger.settle() for the request and for the reconcile command alike.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.models import (
    BlockchainTransaction,
    MedicineBatch,
    MedicineUnit,
    Organisation,
    Recall,
    Redemption,
    Role,
    Sale,
    ScratchVerifier,
    Shipment,
    ShipmentItem,
    UnitGroup,
)

REGISTER_BATCH = "RegisterMedicineBatch"
REGISTER_UNITS = "RegisterMedicineUnits"
TRANSFER = "TransferMedicine"
ACCEPT = "AcceptShipment"
REJECT = "RejectShipment"
CANCEL = "CancelShipment"
RECORD_SALE = "RecordSale"
REDEEM = "RedeemUnit"
REQUEST_RECALL = "RequestRecall"
APPROVE_RECALL = "ApproveRecall"
REJECT_RECALL = "RejectRecall"
# The status a shipment has after each decision.
DECIDED = {ACCEPT: "ACCEPTED", REJECT: "REJECTED", CANCEL: "CANCELLED"}
# The status a recall has after each decision.
RECALL_DECIDED = {APPROVE_RECALL: "APPROVED", REJECT_RECALL: "REJECTED"}
# As the routes of chaincode/src/shipment.ts: what a unit becomes when this role accepts it, and
# what it is again when this role's shipment is rejected or cancelled.
ARRIVES = {"DISTRIBUTOR": "AT_DISTRIBUTOR", "PHARMACY": "AT_PHARMACY"}
HOLDS = {"MANUFACTURER": "REGISTERED", "DISTRIBUTOR": "AT_DISTRIBUTOR"}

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


def units_registered(session: Session, row: BlockchainTransaction) -> None:
    # Their owner and status were saved as the ledger now has them.
    session.execute(
        update(MedicineUnit)
        .where(MedicineUnit.group_id == uuid.UUID(row.entity_id))
        .values(synced_at=func.now())
    )


def remove_units(session: Session, row: BlockchainTransaction) -> None:
    group_id = uuid.UUID(row.entity_id)
    mine = select(MedicineUnit.id).where(MedicineUnit.group_id == group_id)
    session.execute(delete(ScratchVerifier).where(ScratchVerifier.unit_id.in_(mine)))
    session.execute(delete(MedicineUnit).where(MedicineUnit.group_id == group_id))
    session.execute(delete(UnitGroup).where(UnitGroup.id == group_id))


def follow(session: Session, row: BlockchainTransaction, **copies) -> None:
    """The stock copies of the units that this transaction locked."""
    session.execute(
        update(MedicineUnit)
        .where(MedicineUnit.pending_tx_id == row.id)
        .values(synced_at=func.now(), **copies)
    )


def units_shipped(session: Session, row: BlockchainTransaction) -> None:
    follow(session, row, status_cache="IN_TRANSIT")


def remove_shipment(session: Session, row: BlockchainTransaction) -> None:
    shipment_id = uuid.UUID(row.entity_id)
    session.execute(delete(ShipmentItem).where(ShipmentItem.shipment_id == shipment_id))
    session.execute(delete(Shipment).where(Shipment.id == shipment_id))


def decide(session: Session, row: BlockchainTransaction) -> tuple[uuid.UUID, uuid.UUID]:
    """Sets the shipment's new status. Returns its sender and its receiver."""
    return session.execute(
        update(Shipment)
        .where(Shipment.id == uuid.UUID(row.entity_id))
        .values(status=DECIDED[row.function_name], decided_at=func.now())
        .returning(Shipment.from_org_id, Shipment.to_org_id)
    ).one()


def role_of(session: Session, organisation_id: uuid.UUID) -> str:
    return session.scalar(
        select(Role.name)
        .join(Organisation, Organisation.role_id == Role.id)
        .where(Organisation.id == organisation_id)
    )


def shipment_accepted(session: Session, row: BlockchainTransaction) -> None:
    _, receiver = decide(session, row)
    status = ARRIVES[role_of(session, receiver)]
    follow(session, row, owner_id_cache=receiver, status_cache=status)


def units_returned(session: Session, row: BlockchainTransaction) -> None:
    sender, _ = decide(session, row)
    follow(session, row, status_cache=HOLDS[role_of(session, sender)])


def forget_reason(table: type) -> Change:
    """For a refused decision of a shipment or a recall."""

    def change(session: Session, row: BlockchainTransaction) -> None:
        # Only while open: the reason of a decision that was made stays.
        session.execute(
            update(table)
            .where(table.id == uuid.UUID(row.entity_id), table.status == "OPEN")
            .values(decision_reason=None)
        )

    return change


def unit_sold(session: Session, row: BlockchainTransaction) -> None:
    follow(session, row, status_cache="SOLD")


def remove_sale(session: Session, row: BlockchainTransaction) -> None:
    # Its own row only, which has its ID. A second sale of a pack made none.
    session.execute(delete(Sale).where(Sale.id == row.id))


def unit_redeemed(session: Session, row: BlockchainTransaction) -> None:
    follow(session, row, status_cache="REDEEMED")


def remove_redemption(session: Session, row: BlockchainTransaction) -> None:
    # Its own row only, which has its ID. The code can then be used again.
    session.execute(delete(Redemption).where(Redemption.id == row.id))


def remove_recall(session: Session, row: BlockchainTransaction) -> None:
    session.execute(delete(Recall).where(Recall.id == uuid.UUID(row.entity_id)))


def recall_decided(session: Session, row: BlockchainTransaction) -> None:
    session.execute(
        update(Recall)
        .where(Recall.id == uuid.UUID(row.entity_id))
        .values(status=RECALL_DECIDED[row.function_name], decided_at=func.now())
    )


# A function that is not here cannot be submitted.
EFFECTS: dict[str, Effect] = {
    REGISTER_BATCH: Effect(on_committed=nothing, on_failed=remove_batch),
    REGISTER_UNITS: Effect(on_committed=units_registered, on_failed=remove_units),
    TRANSFER: Effect(on_committed=units_shipped, on_failed=remove_shipment),
    ACCEPT: Effect(on_committed=shipment_accepted, on_failed=nothing),
    REJECT: Effect(on_committed=units_returned, on_failed=forget_reason(Shipment)),
    CANCEL: Effect(on_committed=units_returned, on_failed=forget_reason(Shipment)),
    RECORD_SALE: Effect(on_committed=unit_sold, on_failed=remove_sale),
    REDEEM: Effect(on_committed=unit_redeemed, on_failed=remove_redemption),
    # The request's row was saved as the ledger now has it: open.
    REQUEST_RECALL: Effect(on_committed=nothing, on_failed=remove_recall),
    APPROVE_RECALL: Effect(on_committed=recall_decided, on_failed=nothing),
    REJECT_RECALL: Effect(on_committed=recall_decided, on_failed=forget_reason(Recall)),
    # The status of an organisation lives only on the ledger.
    "ApproveOrganisation": Effect(nothing, nothing),
    "SuspendOrganisation": Effect(nothing, nothing),
}
