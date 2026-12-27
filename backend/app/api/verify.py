"""The buyer's check of a pack. Public: no session is read, so there is no CSRF header either."""

from fastapi import APIRouter, Response

from app.api.deps import DbSession, Gateway, IdempotencyKey
from app.schemas.verify import CheckOut, OfflineBundle, RedeemRequest, ScanRequest
from app.services import redemption, verification

router = APIRouter(prefix="/api/v1/verify")


@router.post("/scan")
def scan(body: ScanRequest, session: DbSession, gateway: Gateway) -> CheckOut:
    return verification.scan(session, gateway, body)


@router.post("/redeem")
def redeem(
    body: RedeemRequest,
    key: IdempotencyKey,
    session: DbSession,
    gateway: Gateway,
    response: Response,
) -> CheckOut:
    answer = redemption.redeem(session, gateway, key, body)
    if answer.result == "WAITING":
        response.status_code = 202
    return answer


@router.get("/offline-bundle")
def offline_bundle(session: DbSession, gateway: Gateway) -> OfflineBundle:
    return verification.offline_bundle(session, gateway)
