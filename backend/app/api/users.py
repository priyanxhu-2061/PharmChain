"""An admin manages the users of their own organisation."""

import uuid

from fastapi import APIRouter

from app.api.deps import Admin, DbSession
from app.schemas.auth import UserOut
from app.schemas.users import UserChange, UserCreate
from app.services import users

router = APIRouter(prefix="/api/v1/users")


@router.get("")
def list_users(admin: Admin, session: DbSession) -> list[UserOut]:
    return users.list_users(session, admin)


@router.post("", status_code=201)
def create_user(body: UserCreate, admin: Admin, session: DbSession) -> UserOut:
    return users.create_user(session, admin, body)


@router.patch("/{user_id}")
def change_user(user_id: uuid.UUID, body: UserChange, admin: Admin, session: DbSession) -> UserOut:
    return users.change_user(session, admin, user_id, body)
