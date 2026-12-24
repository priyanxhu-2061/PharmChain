"""The manufacturer or the regulator asks for a batch's recall, and the regulator decides."""

import uuid
from typing import Annotated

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
from app.schemas.recalls import RecallChangeOut, RecallCreate, RecallOut
from app.schemas.shipments import Reason
from app.services import recalls
from app.services.effects import APPROVE_RECALL, REJECT_RECALL
from app.services.users import CurrentUser

router = APIRouter(prefix="/api/v1/recalls")

# Only the regulator decides, which is checked with the recall (services/recalls.py): first
# whether it exists for this user.
Party = Annotated[CurrentUser, Depends(require_role("MANUFACTURER", "REGULATOR"))]


@router.get("")
def list_recalls(
    user: SignedIn, session: DbSession, limit: Limit = 50, offset: Offset = 0
) -> list[RecallOut]:
    return recalls.list_recalls(session, user, limit, offset)


@router.get("/{recall_id}")
def get_recall(recall_id: uuid.UUID, user: SignedIn, session: DbSession) -> RecallOut:
    return recalls.get_recall(session, user, recall_id)


def reply(written: tuple[RecallChangeOut, bool], response: Response) -> RecallChangeOut:
    result, unsettled = written
    # By the write that this answers. result.pending is about the recall.
    if unsettled:
        response.status_code = 202
    return result


@router.post("", status_code=201)
def request_recall(
    body: RecallCreate,
    key: IdempotencyKey,
    user: Party,
    session: DbSession,
    gateway: Gateway,
    response: Response,
) -> RecallChangeOut:
    return reply(recalls.request_recall(session, gateway, user, key, body), response)


@router.post("/{recall_id}/approve")
def approve(
    recall_id: uuid.UUID,
    key: IdempotencyKey,
    user: Party,
    session: DbSession,
    gateway: Gateway,
    response: Response,
) -> RecallChangeOut:
    written = recalls.decide(session, gateway, user, key, recall_id, APPROVE_RECALL)
    return reply(written, response)


@router.post("/{recall_id}/reject")
def reject(
    recall_id: uuid.UUID,
    body: Reason,
    key: IdempotencyKey,
    user: Party,
    session: DbSession,
    gateway: Gateway,
    response: Response,
) -> RecallChangeOut:
    written = recalls.decide(session, gateway, user, key, recall_id, REJECT_RECALL, body.reason)
    return reply(written, response)
