"""The regulator opens a case about one pack, and closes it once with a decision."""

import uuid

from fastapi import APIRouter

from app.api.deps import DbSession, Limit, Offset
from app.api.organisations import Regulator
from app.schemas.review import CaseClose, CaseCreate, CaseOut, CaseStatus
from app.services import investigations

router = APIRouter(prefix="/api/v1/investigations")

# No Idempotency-Key: nothing goes to the ledger, and a repeated request is refused with 409.


@router.get("")
def list_cases(
    user: Regulator,
    session: DbSession,
    status: CaseStatus | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[CaseOut]:
    return investigations.list_cases(session, status, limit, offset)


@router.post("", status_code=201)
def open_case(body: CaseCreate, user: Regulator, session: DbSession) -> CaseOut:
    return investigations.open_case(session, user, body.unit_code)


@router.post("/{case_id}/close")
def close_case(case_id: uuid.UUID, body: CaseClose, user: Regulator, session: DbSession) -> CaseOut:
    return investigations.close_case(session, user, case_id, body)
