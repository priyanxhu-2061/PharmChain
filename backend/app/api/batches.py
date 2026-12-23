"""A manufacturer registers batches and sees its own."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.api.deps import DbSession, Gateway, IdempotencyKey, Limit, Offset, require_role
from app.schemas.catalogue import BatchCreate, BatchOut
from app.services import catalogue
from app.services.users import CurrentUser

router = APIRouter(prefix="/api/v1/batches")

Manufacturer = Annotated[CurrentUser, Depends(require_role("MANUFACTURER"))]


@router.get("")
def list_batches(
    user: Manufacturer, session: DbSession, limit: Limit = 50, offset: Offset = 0
) -> list[BatchOut]:
    return catalogue.list_batches(session, user, limit, offset)


@router.get("/{batch_id}")
def get_batch(batch_id: uuid.UUID, user: Manufacturer, session: DbSession) -> BatchOut:
    return catalogue.get_batch(session, user, batch_id)


@router.post("", status_code=201)
def create_batch(
    body: BatchCreate,
    key: IdempotencyKey,
    user: Manufacturer,
    session: DbSession,
    gateway: Gateway,
    response: Response,
) -> BatchOut:
    batch = catalogue.create_batch(session, gateway, user, key, body)
    if batch.status == "PENDING":
        response.status_code = 202
    return batch
