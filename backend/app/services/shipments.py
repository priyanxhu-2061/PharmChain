"""Shipments: the sender's units travel until the receiver accepts or rejects them, or the sender
cancels. The contract decides what may be done; our copies only answer searches."""

import uuid

from sqlalchemy import String, Uuid, cast, exists, or_, select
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


def arriving(organisation_id: uuid.UUID):
    """Of a unit: an acceptance that will make it this organisation's is not settled yet."""
    return (
        exists()
        .where(
            BlockchainTransaction.id == MedicineUnit.pending_tx_id,
            BlockchainTransaction.function_name == ACCEPT,
            Shipment.id == cast(BlockchainTransaction.entity_id, Uuid),
            Shipment.to_org_id == organisation_id,
        )
        .correlate(MedicineUnit)
    )


def answer(
    session: Session,
    actor: CurrentUser,
    key: uuid.UUID,
    outcome: ledger.Outcome,
    saved: list[ShipmentChangeOut],
) -> tuple[ShipmentChangeOut, bool]:
    """The answer to a write, and whether that write is unsettled. saved holds the answer as it
    was before the ledger was asked: after a commit on Fabric, a database that has stopped
    answering must not turn it into an error."""
    unsettled = outcome.status == "PENDING"
    if not outcome.replayed:
        changes = {"pending": unsettled, "tx_id": outcome.tx_id}
        return saved[0].model_copy(update=changes), unsettled
    # A repeated request: the shipment as it is now.
    try:
        now = get_shipment(session, actor, uuid.UUID(outcome.entity_id))
    except ApiError:
        # The reconcile command may have removed it since the row was read.
        ledger.raise_if_failed(ledger.by_key(session, ledger.stored_key(actor, key)))
        raise
    again = ShipmentChangeOut(
        id=now.id,
        from_msp=now.from_msp,
        to_msp=now.to_msp,
        status=now.status,
        # Of the shipment, which another write may be changing by now.
        pending=now.pending,
        tx_id=outcome.tx_id,
        unit_codes=now.unit_codes,
    )
    return again, unsettled


def create_shipment(
    session: Session,
    gateway: GatewayClient,
    actor: CurrentUser,
    key: uuid.UUID,
    new: ShipmentCreate,
) -> tuple[ShipmentChangeOut, bool]:
    shipment_id = uuid.uuid4()
    saved: list[ShipmentChangeOut] = []

    def prepare(row_id: uuid.UUID) -> dict:
        receiver = session.scalar(select(Organisation.id).where(Organisation.msp_id == new.to_msp))
        if receiver is None:
            raise ApiError(404, "NOT_FOUND", "no such organisation")
        if receiver == actor.organisation_id:
            raise ApiError(400, "INVALID_INPUT", "an organisation cannot ship to itself")
        units = session.execute(
            select(
                MedicineUnit.id,
                MedicineUnit.unit_code,
                MedicineUnit.owner_id_cache,
                arriving(actor.organisation_id).label("arriving"),
            )
            .where(MedicineUnit.unit_code.in_(new.unit_codes))
            .order_by(MedicineUnit.unit_code)
        ).all()
        # Our copy of the owner authorises nothing. It keeps others from holding a unit with a
        # request that the contract would refuse, and from learning that its code exists.
        others = [unit for unit in units if unit.owner_id_cache != actor.organisation_id]
        if len(units) == len(new.unit_codes) and others and all(unit.arriving for unit in others):
            raise ApiError(
                409, "CHANGE_PENDING", "an earlier change is not settled yet; try again later"
            )
        if len(units) != len(new.unit_codes) or others:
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


def check_open(shipment: Shipment) -> None:
    # The contract answers a shipment once. A request that it would refuse must not hold units
    # that may have moved on since.
    if shipment.status != "OPEN":
        raise ApiError(409, "INVALID_STATE", "the shipment is already decided")


def decide(
    session: Session,
    gateway: GatewayClient,
    actor: CurrentUser,
    key: uuid.UUID,
    shipment_id: uuid.UUID,
    operation: str,
    reason: str | None = None,
) -> tuple[ShipmentChangeOut, bool]:
    """Accept, reject or cancel."""
    saved: list[ShipmentChangeOut] = []

    def prepare(row_id: uuid.UUID) -> dict:
        shipment = find(session, actor, shipment_id)[0]
        party = shipment.from_org_id if operation == CANCEL else shipment.to_org_id
        if actor.organisation_id != party:
            who = "sender cancels" if operation == CANCEL else "receiver accepts or rejects"
            raise ApiError(403, "FORBIDDEN", f"only the {who} a shipment")
        check_open(shipment)
        units = units_of(session, shipment_id)
        ledger.take(session, MedicineUnit, [unit.id for unit in units], row_id)
        # Read again: it may have been decided, or removed, while we waited for the units.
        shipment, from_msp, to_msp, _ = find(session, actor, shipment_id)
        check_open(shipment)
        if reason is not None:
            shipment.decision_reason = reason
        saved.append(
            ShipmentChangeOut(
                id=shipment_id,
                from_msp=from_msp,
                to_msp=to_msp,
                status="OPEN",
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
    result, unsettled = answer(session, actor, key, outcome, saved)
    if not outcome.replayed and not unsettled:
        result = result.model_copy(update={"status": DECIDED[operation]})
    return result, unsettled
