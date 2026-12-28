"""What the regulator reads of the buyers' checks: the packs with alerts, one pack, and one check
by the reference that a buyer quotes."""

from fastapi import APIRouter

from app.api.deps import DbSession, Limit, Offset
from app.api.organisations import Regulator
from app.schemas.catalogue import Code
from app.schemas.review import AlertedPackOut, ExaminedPackOut, FoundCheckOut
from app.services import alerts, investigations

router = APIRouter(prefix="/api/v1")


@router.get("/alerts")
def list_alerts(
    user: Regulator, session: DbSession, limit: Limit = 50, offset: Offset = 0
) -> list[AlertedPackOut]:
    return alerts.list_packs(session, limit, offset)


@router.get("/alerts/{unit_code}")
def examine_pack(unit_code: Code, user: Regulator, session: DbSession) -> ExaminedPackOut:
    return investigations.examine(session, unit_code)


@router.get("/checks/{reference}")
def find_check(reference: str, user: Regulator, session: DbSession) -> FoundCheckOut:
    return alerts.find_check(session, reference)
