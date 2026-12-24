"""Shipments: the sender's units travel until the receiver accepts or rejects them, or the sender
cancels. The contract decides what may be done; our copies only answer searches."""

import uuid

from sqlalchemy import String, cast, exists, or_, select, update
from sqlalchemy.orm import Session, aliased

from app.core.errors import ApiError
from app.core.hashing import shipment_reason_hash
from app.models import BlockchainTransaction, MedicineUnit, Organisation, Shipment, ShipmentItem
from app.schemas.shipments import (
    ShipmentChangeOut,
    ShipmentCreate,
    ShipmentDetailOut,
    ShipmentOut,
)
from app.services import ledger
from app.services.effects import ACCEPT, CANCEL, DECIDED, REJECT, TRANSFER
from app.services.gateway import GatewayClient
from app.services.users import CurrentUser

ACTIONS = {ACCEPT: "shipment.accept", REJECT: "shipment.reject", CANCEL: "shipment.cancel"}
Sender = aliased(Organisation)
Receiver = aliased(Organisation)
# Derived from the transactions, so that it can never disagree with them.
PENDING = exists().where(
    BlockchainTransaction.entity_id == cast(Shipment.id, String),
    BlockchainTransaction.entity_type == ledger.SHIPMENT,
    BlockchainTransaction.status == "PENDING",
)


def readable(actor: CurrentUser):
    """The shipments that exist for this user: rows of (Shipment, from_msp, to_msp, pending)."""
    query = (
        select(Shipment, Sender.msp_id, Receiver.msp_id, PENDING.label("pending"))
        .join(Sender, Sender.id == Shipment.from_org_id)
        .join(Receiver, Receiver.id == Shipment.to_org_id)
        # Not the copy this session may already hold.
        .execution_options(populate_existing=True)
    )
    if actor.role == "REGULATOR":
        return query
    mine = actor.organisation_id
    return query.where(or_(Shipment.from_org_id == mine, Shipment.to_org_id == mine))


def find(session: Session, actor: CurrentUser, shipment_id: uuid.UUID):
    row = session.execute(readable(actor).where(Shipment.id == shipment_id)).one_or_none()
    # The same answer for no such shipment and for one between others.
    if row is None:
        raise ApiError(404, "NOT_FOUND", "no such shipment")
    return row


def units_of(session: Session, shipment_id: uuid.UUID) -> list:
    """(id, unit_code) of each unit, in the order of the codes."""
    return session.execute(
        select(MedicineUnit.id, MedicineUnit.unit_code)
        .join(ShipmentItem, ShipmentItem.unit_id == MedicineUnit.id)
        .where(ShipmentItem.shipment_id == shipment_id)
        .order_by(MedicineUnit.unit_code)
    ).all()


def shown(shipment: Shipment, from_msp: str, to_msp: str, pending: bool) -> ShipmentOut:
    return ShipmentOut(
        id=shipment.id,
        from_msp=from_msp,
        to_msp=to_msp,
        status=shipment.status,
        pending=pending,
        note=shipment.note,
        decision_reason=shipment.decision_reason,
        created_at=shipment.created_at,
        decided_at=shipment.decided_at,
    )


def list_shipments(
    session: Session,
    actor: CurrentUser,
    direction: str | None,
    status: str | None,
    limit: int,
    offset: int,
) -> list[ShipmentOut]:
    query = readable(actor)
    if direction:
        # The regulator sends and receives nothing: an empty list would mislead.
        if actor.role == "REGULATOR":
            raise ApiError(400, "INVALID_INPUT", "the regulator has no direction to filter by")
        side = Shipment.to_org_id if direction == "in" else Shipment.from_org_id
        query = query.where(side == actor.organisation_id)
    if status:
        query = query.where(Shipment.status == status)
    newest_first = query.order_by(Shipment.created_at.desc(), Shipment.id.desc())
    return [shown(*row) for row in session.execute(newest_first.limit(limit).offset(offset))]


def get_shipment(session: Session, actor: CurrentUser, shipment_id: uuid.UUID) -> ShipmentDetailOut:
    summary = shown(*find(session, actor, shipment_id))
    codes = [unit.unit_code for unit in units_of(session, shipment_id)]
    return ShipmentDetailOut(**summary.model_dump(), unit_codes=codes)


def answer(
    session: Session,
    actor: CurrentUser,
    key: uuid.UUID,
    outcome: ledger.Outcome,
    saved: list[ShipmentChangeOut],
) -> ShipmentChangeOut:
    """The answer to a write. saved holds it as it was before the ledger was asked: after a commit
    on Fabric, a database that has stopped answering must not turn the answer into an error."""
    pending = outcome.status == "PENDING"
    if not outcome.replayed:
        changes = {"pending": pending, "tx_id": outcome.tx_id}
        return saved[0].model_copy(update=changes)
    # A repeated request: the shipment as it is now.
    try:
        now = get_shipment(session, actor, uuid.UUID(outcome.entity_id))
    except ApiError:
        # The reconcile command may have removed it since the row was read.
        ledger.raise_if_failed(ledger.by_key(session, ledger.stored_key(actor, key)))
        raise
    return ShipmentChangeOut(
        id=now.id,
        from_msp=now.from_msp,
        to_msp=now.to_msp,
        status=now.status,
        pending=pending,
        tx_id=outcome.tx_id,
        unit_codes=now.unit_codes,
    )


def create_shipment(
    session: Session,
    gateway: GatewayClient,
    actor: CurrentUser,
    key: uuid.UUID,
    new: ShipmentCreate,
) -> ShipmentChangeOut:
    shipment_id = uuid.uuid4()
    saved: list[ShipmentChangeOut] = []

    def prepare(row_id: uuid.UUID) -> dict:
        receiver = session.scalar(select(Organisation.id).where(Organisation.msp_id == new.to_msp))
        if receiver is None:
            raise ApiError(404, "NOT_FOUND", "no such organisation")
        if receiver == actor.organisation_id:
            raise ApiError(400, "INVALID_INPUT", "an organisation cannot ship to itself")
        # Not narrowed to the sender's stock: whether they are theirs, the contract decides.
        units = session.execute(
            select(MedicineUnit.id, MedicineUnit.unit_code)
            .where(MedicineUnit.unit_code.in_(new.unit_codes))
            .order_by(MedicineUnit.unit_code)
        ).all()
        if len(units) != len(new.unit_codes):
            raise ApiError(404, "NOT_FOUND", "no such unit")
        ledger.take(session, MedicineUnit, [unit.id for unit in units], row_id)
        session.add(
            Shipment(
                id=shipment_id,
                from_org_id=actor.organisation_id,
                to_org_id=receiver,
                status="OPEN",
                note=new.note,
                created_by=actor.id,
            )
        )
        session.flush()  # the models have no relationship(), so the parent goes first
        session.add_all(ShipmentItem(shipment_id=shipment_id, unit_id=unit.id) for unit in units)
        unit_codes = [unit.unit_code for unit in units]
        saved.append(
            ShipmentChangeOut(
                id=shipment_id,
                from_msp=actor.msp_id,
                to_msp=new.to_msp,
                status="OPEN",
                pending=True,
                tx_id=None,
                unit_codes=unit_codes,
            )
        )
        return {"shipmentId": str(shipment_id), "toMsp": new.to_msp, "unitIdsJson": unit_codes}

    outcome = ledger.submit(
        session,
        gateway,
        actor,
        key=key,
        operation=TRANSFER,
        request=new.model_dump(mode="json"),
        entity_type=ledger.SHIPMENT,
        entity_id=str(shipment_id),
        action="shipment.create",
        prepare=prepare,
    )
    return answer(session, actor, key, outcome, saved)


def decide(
    session: Session,
    gateway: GatewayClient,
    actor: CurrentUser,
    key: uuid.UUID,
    shipment_id: uuid.UUID,
    operation: str,
    reason: str | None = None,
) -> ShipmentChangeOut:
    """Accept, reject or cancel."""
    saved: list[ShipmentChangeOut] = []

    def prepare(row_id: uuid.UUID) -> dict:
        shipment = find(session, actor, shipment_id)[0]
        party = shipment.from_org_id if operation == CANCEL else shipment.to_org_id
        if actor.organisation_id != party:
            who = "sender cancels" if operation == CANCEL else "receiver accepts or rejects"
            raise ApiError(403, "FORBIDDEN", f"only the {who} a shipment")
        units = units_of(session, shipment_id)
        ledger.take(session, MedicineUnit, [unit.id for unit in units], row_id)
        if reason is not None:
            # Only while it is open, asked of the database now that the units are held: the
            # reason of a decision made earlier must stay. Whether this one may still be made,
            # the contract decides, not our copy of the status.
            session.execute(
                update(Shipment)
                .where(Shipment.id == shipment_id, Shipment.status == "OPEN")
                .values(decision_reason=reason)
            )
        # Read again: it may have been decided, or removed, while we waited for the units.
        shipment, from_msp, to_msp, _ = find(session, actor, shipment_id)
        saved.append(
            ShipmentChangeOut(
                id=shipment_id,
                from_msp=from_msp,
                to_msp=to_msp,
                status=shipment.status,
                pending=True,
                tx_id=None,
                unit_codes=[unit.unit_code for unit in units],
            )
        )
        args = {"shipmentId": str(shipment_id)}
        if reason is not None:
            args["reasonHash"] = shipment_reason_hash(shipment_id, reason)
        return args

    outcome = ledger.submit(
        session,
        gateway,
        actor,
        key=key,
        operation=operation,
        request={"shipmentId": str(shipment_id), "reason": reason},
        entity_type=ledger.SHIPMENT,
        entity_id=str(shipment_id),
        action=ACTIONS[operation],
        prepare=prepare,
    )
    result = answer(session, actor, key, outcome, saved)
    if not outcome.replayed and outcome.status == "COMMITTED":
        return result.model_copy(update={"status": DECIDED[operation]})
    return result
