"""The buyer's check of a pack. Public: no session is read, so there is no CSRF header either."""

from fastapi import APIRouter

from app.api.deps import DbSession, Gateway
from app.schemas.verify import CheckOut, ScanRequest
from app.services import verification

router = APIRouter(prefix="/api/v1/verify")


@router.post("/scan")
def scan(body: ScanRequest, session: DbSession, gateway: Gateway) -> CheckOut:
    return verification.scan(session, gateway, body)
