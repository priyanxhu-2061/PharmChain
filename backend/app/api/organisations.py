"""Everyone sees the organisations; the regulator approves and suspends them."""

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
from app.schemas.organisations import OrganisationOut, StatusChangeOut
from app.services import organisations
from app.services.users import CurrentUser

router = APIRouter(prefix="/api/v1/organisations")

Regulator = Annotated[CurrentUser, Depends(require_role("REGULATOR"))]


@router.get("")
def list_organisations(
    user: SignedIn, session: DbSession, gateway: Gateway, limit: Limit = 50, offset: Offset = 0
) -> list[OrganisationOut]:
    return organisations.list_organisations(session, gateway, user, limit, offset)


def change(session, gateway, user, key, organisation_id, operation, response) -> StatusChangeOut:
    result = organisations.change_status(session, gateway, user, key, organisation_id, operation)
    if result.status == "PENDING":
        response.status_code = 202
    return result


@router.post("/{organisation_id}/approve")
def approve(
    organisation_id: uuid.UUID,
    key: IdempotencyKey,
    user: Regulator,
    session: DbSession,
    gateway: Gateway,
    response: Response,
) -> StatusChangeOut:
    return change(session, gateway, user, key, organisation_id, "approve", response)


@router.post("/{organisation_id}/suspend")
def suspend(
    organisation_id: uuid.UUID,
    key: IdempotencyKey,
    user: Regulator,
    session: DbSession,
    gateway: Gateway,
    response: Response,
) -> StatusChangeOut:
    return change(session, gateway, user, key, organisation_id, "suspend", response)
