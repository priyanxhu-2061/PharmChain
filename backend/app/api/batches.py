"""A manufacturer registers batches and sees its own. The regulator sees every batch."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import DbSession, Gateway, IdempotencyKey, Limit, Offset, require_role
from app.schemas.catalogue import BatchCreate, BatchOut, Code
from app.services import catalogue
from app.services.users import CurrentUser

router = APIRouter(prefix="/api/v1/batches")

Manufacturer = Annotated[CurrentUser, Depends(require_role("MANUFACTURER"))]
Reader = Annotated[CurrentUser, Depends(require_role("MANUFACTURER", "REGULATOR"))]
# A part of a batch number. It has the same rules as a whole one.
BatchNo = Annotated[Code | None, Query(alias="batchNo")]


@router.get("")
def list_batches(
    user: Reader,
    session: DbSession,
    batch_no: BatchNo = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[BatchOut]:
    return catalogue.list_batches(session, user, batch_no, limit, offset)


@router.get("/{batch_id}")
def get_batch(batch_id: uuid.UUID, user: Reader, session: DbSession) -> BatchOut:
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
