"""A manufacturer registers units of a batch and gets their labels, once. Whoever holds packs
sees them as stock, and the history of each."""

import uuid

from fastapi import APIRouter, Response

from app.api.batches import Manufacturer
from app.api.deps import DbSession, Gateway, IdempotencyKey, Limit, Offset, SignedIn
from app.schemas.catalogue import Code
from app.schemas.units import HistoryOut, UnitGroupOut, UnitOut, UnitsCreate, UnitStatus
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


@router.get("/units")
def list_units(
    user: SignedIn,
    session: DbSession,
    batch_id: uuid.UUID | None = None,
    status: UnitStatus | None = None,
    unit_code: Code | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[UnitOut]:
    return units.list_units(session, user, batch_id, status, unit_code, limit, offset)


@router.get("/units/{code}/history")
def unit_history(code: Code, user: SignedIn, session: DbSession, gateway: Gateway) -> HistoryOut:
    return units.unit_history(session, gateway, user, code)
