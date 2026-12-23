"""Everyone signed in reads all medicines; a manufacturer adds its own."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import DbSession, Limit, Offset, SignedIn, require_role
from app.schemas.catalogue import MedicineCreate, MedicineOut
from app.services import catalogue
from app.services.users import CurrentUser

router = APIRouter(prefix="/api/v1/medicines")

Manufacturer = Annotated[CurrentUser, Depends(require_role("MANUFACTURER"))]


@router.get("")
def list_medicines(
    user: SignedIn, session: DbSession, limit: Limit = 50, offset: Offset = 0
) -> list[MedicineOut]:
    return catalogue.list_medicines(session, limit, offset)


@router.post("", status_code=201)
def create_medicine(body: MedicineCreate, user: Manufacturer, session: DbSession) -> MedicineOut:
    return catalogue.create_medicine(session, user, body)
