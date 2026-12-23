"""Business rules for logging in and for managing users."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser
from app.core import security
from app.core.errors import ApiError
from app.models import AuditLog, Organisation, Role, User
from app.schemas.auth import UserOut
from app.schemas.users import UserChange, UserCreate


def check_login(session: Session, email: str, password: str) -> CurrentUser | None:
    """The user with a new token, or None. "email" is already in lower case."""
    row = session.execute(
        select(User, Organisation.msp_id, Role.name)
        .join(Organisation, Organisation.id == User.organisation_id)
        .join(Role, Role.id == Organisation.role_id)
        .where(User.email == email)
    ).one_or_none()
    # One password check whether or not the email exists, so that both take as long.
    password_hash = row[0].password_hash if row else security.dummy_hash()
    matches = security.password_matches(password_hash, password)
    if row is None or not matches or not row[0].is_active:
        return None
    user, msp_id, role = row
    token, csrf = security.create_token(user.id, msp_id, role, user.is_admin, user.password_hash)
    return CurrentUser(
        user.id, user.organisation_id, user.email, msp_id, role, user.is_admin, token, csrf
    )


def audit(session: Session, actor: CurrentUser, action: str, user_id: uuid.UUID) -> None:
    session.add(
        AuditLog(user_id=actor.id, action=action, entity_type="user", entity_id=str(user_id))
    )


def shown(admin: CurrentUser, user: User) -> UserOut:
    # Only used for the admin's own organisation, so its MSP ID and role are the admin's.
    return UserOut(
        id=user.id,
        email=user.email,
        organisation_id=user.organisation_id,
        msp_id=admin.msp_id,
        role=admin.role,
        is_admin=user.is_admin,
        is_active=user.is_active,
    )


def list_users(session: Session, admin: CurrentUser) -> list[UserOut]:
    users = session.scalars(
        select(User).where(User.organisation_id == admin.organisation_id).order_by(User.email)
    )
    return [shown(admin, user) for user in users]


def create_user(session: Session, admin: CurrentUser, new: UserCreate) -> UserOut:
    user = User(
        organisation_id=admin.organisation_id,
        email=new.email,  # the model lower-cases it
        password_hash=security.hasher.hash(new.password),
        is_admin=new.is_admin,
    )
    session.add(user)
    session.flush()  # a taken email is refused here, and the ID is filled in
    audit(session, admin, "user.create", user.id)
    result = shown(admin, user)
    session.commit()
    return result


def change_user(
    session: Session, admin: CurrentUser, user_id: uuid.UUID, change: UserChange
) -> UserOut:
    user = session.get(User, user_id)
    # The same answer for no such user and for another organisation's.
    if user is None or user.organisation_id != admin.organisation_id:
        raise ApiError(404, "NOT_FOUND", "no such user")
    # So that an organisation cannot be left without an admin.
    if user.id == admin.id and (change.is_active is False or change.is_admin is False):
        raise ApiError(403, "OWN_ACCOUNT", "you cannot deactivate or demote yourself")

    if change.password is not None:
        # Also ends the user's open sessions (app/api/deps.py).
        user.password_hash = security.hasher.hash(change.password)
        audit(session, admin, "user.set_password", user.id)
    if change.is_active is not None and change.is_active != user.is_active:
        user.is_active = change.is_active
        audit(session, admin, "user.activate" if user.is_active else "user.deactivate", user.id)
    if change.is_admin is not None and change.is_admin != user.is_admin:
        user.is_admin = change.is_admin
        action = "user.grant_admin" if user.is_admin else "user.revoke_admin"
        audit(session, admin, action, user.id)

    result = shown(admin, user)
    session.commit()
    return result
