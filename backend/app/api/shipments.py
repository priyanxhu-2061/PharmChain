"""A sender ships units; the receiver accepts or rejects them, or the sender cancels."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response

from app.api.deps import (
    DbSession,
    Gateway,
    IdempotencyKey,
    Limit,
    Offset,
    SignedIn,
    require_role,
)
from app.schemas.shipments import (
    Reason,
    ShipmentChangeOut,
    ShipmentCreate,
    ShipmentDetailOut,
    ShipmentOut,
)
from app.services import shipments
from app.services.effects import ACCEPT, CANCEL, REJECT
from app.services.users import CurrentUser

router = APIRouter(prefix="/api/v1/shipments")

Shipper = Annotated[CurrentUser, Depends(require_role("MANUFACTURER", "DISTRIBUTOR"))]


@router.get("")
def list_shipments(
    user: SignedIn,
    session: DbSession,
    direction: Literal["in", "out"] | None = None,
    status: Literal["OPEN", "ACCEPTED", "REJECTED", "CANCELLED"] | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[ShipmentOut]:
    return shipments.list_shipments(session, user, direction, status, limit, offset)


@router.get("/{shipment_id}")
def get_shipment(shipment_id: uuid.UUID, user: SignedIn, session: DbSession) -> ShipmentDetailOut:
    return shipments.get_shipment(session, user, shipment_id)


def reply(written: tuple[ShipmentChangeOut, bool], response: Response) -> ShipmentChangeOut:
    result, unsettled = written
    # By the write that this answers. result.pending is about the shipment.
    if unsettled:
        response.status_code = 202
    return result


@router.post("", status_code=201)
def create_shipment(
    body: ShipmentCreate,
    key: IdempotencyKey,
    user: Shipper,
    session: DbSession,
    gateway: Gateway,
    response: Response,
) -> ShipmentChangeOut:
    return reply(shipments.create_shipment(session, gateway, user, key, body), response)


# Who of the two parties may do each is checked with the shipment (services/shipments.py).


@router.post("/{shipment_id}/accept")
def accept(
    shipment_id: uuid.UUID,
    key: IdempotencyKey,
    user: SignedIn,
    session: DbSession,
    gateway: Gateway,
    response: Response,
) -> ShipmentChangeOut:
    written = shipments.decide(session, gateway, user, key, shipment_id, ACCEPT)
    return reply(written, response)


@router.post("/{shipment_id}/reject")
def reject(
    shipment_id: uuid.UUID,
    body: Reason,
    key: IdempotencyKey,
    user: SignedIn,
    session: DbSession,
    gateway: Gateway,
    response: Response,
) -> ShipmentChangeOut:
    written = shipments.decide(session, gateway, user, key, shipment_id, REJECT, body.reason)
    return reply(written, response)


@router.post("/{shipment_id}/cancel")
def cancel(
    shipment_id: uuid.UUID,
    body: Reason,
    key: IdempotencyKey,
    user: SignedIn,
    session: DbSession,
    gateway: Gateway,
    response: Response,
) -> ShipmentChangeOut:
    written = shipments.decide(session, gateway, user, key, shipment_id, CANCEL, body.reason)
    return reply(written, response)
