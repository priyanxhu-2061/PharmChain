"""A manufacturer registers units of a batch and gets their labels, once."""

import uuid

from fastapi import APIRouter, Response

from app.api.batches import Manufacturer
from app.api.deps import DbSession, Gateway, IdempotencyKey
from app.schemas.units import UnitGroupOut, UnitsCreate
from app.services import units

router = APIRouter(prefix="/api/v1")


@router.post("/batches/{batch_id}/units", status_code=201)
def register_units(
    batch_id: uuid.UUID,
    body: UnitsCreate,
    key: IdempotencyKey,
    user: Manufacturer,
    session: DbSession,
    gateway: Gateway,
    response: Response,
) -> UnitGroupOut:
    # The labels must stay in no cache. Errors say so too (core/errors.py).
    response.headers["Cache-Control"] = "no-store"
    group = units.register_units(session, gateway, user, key, batch_id, body.count)
    if group.status == "PENDING":
        response.status_code = 202
    return group
