"""A pharmacy records its sales and sees them."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.api.deps import DbSession, Gateway, IdempotencyKey, Limit, Offset, require_role
from app.schemas.sales import SaleChangeOut, SaleCreate, SaleOut
from app.services import sales
from app.services.users import CurrentUser

router = APIRouter(prefix="/api/v1/sales")

Pharmacy = Annotated[CurrentUser, Depends(require_role("PHARMACY"))]


@router.get("")
def list_sales(
    user: Pharmacy, session: DbSession, limit: Limit = 50, offset: Offset = 0
) -> list[SaleOut]:
    return sales.list_sales(session, user, limit, offset)


@router.post("", status_code=201)
def record_sale(
    body: SaleCreate,
    key: IdempotencyKey,
    user: Pharmacy,
    session: DbSession,
    gateway: Gateway,
    response: Response,
) -> SaleChangeOut:
    sale = sales.record_sale(session, gateway, user, key, body)
    if sale.pending:
        response.status_code = 202
    return sale
