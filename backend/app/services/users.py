"""Who a user is, logging in, and managing users."""

import uuid
from dataclasses import dataclass, field

from sqlalchemy import ColumnElement, Row, select
from sqlalchemy.orm import Session

from app.core import security
from app.core.errors import ApiError
from app.models import AuditLog, Organisation, Role, User
from app.schemas.auth import UserOut
from app.schemas.users import UserChange, UserCreate

# Names the API itself, for a buyer's check, which needs no account.
SERVICE = "service:verify"


@dataclass(frozen=True, kw_only=True)
class CurrentUser:
    # None for service_actor(): nobody is signed in.
    id: uuid.UUID | None
    organisation_id: uuid.UUID
    email: str
    msp_id: str
    role: str
    is_admin: bool
    # Left out when the object is printed.
    csrf: str = field(repr=False)

    @property
    def subject(self) -> str:
        """Who asks, as a gateway token names them."""
        return SERVICE if self.id is None else str(self.id)


def find_account(session: Session, condition: ColumnElement[bool]) -> Row | None:
    """A user with their organisation's MSP ID and role. Plain values, not a model object,
    so that they stay readable after the transaction has ended."""
    return session.execute(
        select(
            User.id, User.organisation_id, User.email, User.password_hash,
            User.is_active, User.is_admin, Organisation.msp_id, Role.name.label("role"),
        )
        .join(Organisation, Organisation.id == User.organisation_id)
        .join(Role, Role.id == Organisation.role_id)
        .where(condition)
    ).one_or_none()  # fmt: skip


def signed_in(account: Row, csrf: str) -> CurrentUser:
    return CurrentUser(
        id=account.id,
        organisation_id=account.organisation_id,
        email=account.email,
        msp_id=account.msp_id,
        role=account.role,
        is_admin=account.is_admin,
        csrf=csrf,
    )


def service_actor(session: Session) -> CurrentUser:
    """For a buyer's check, which no signed-in user asks for: what it reads from the ledger and
    the write that uses a code. It acts for the regulator, because the contract lets nobody else
    redeem a pack. This reads the database, so end the transaction before asking a gateway."""
    account = session.execute(
        select(Organisation.id, Organisation.msp_id, Role.name.label("role"))
        .join(Role, Role.id == Organisation.role_id)
        .where(Role.name == "REGULATOR")
    ).one()
    return CurrentUser(
        id=None,
        organisation_id=account.id,
        email="",
        msp_id=account.msp_id,
        role=account.role,
        is_admin=False,
        csrf="",
    )


def check_login(session: Session, email: str, password: str) -> tuple[CurrentUser, str] | None:
    """The user and a new session token, or None. "email" is already in lower case."""
    account = find_account(session, User.email == email)
    # Ends the transaction: waiting for Argon2 must not hold a database connection.
    session.rollback()
    # One password check whether or not the email exists, so that both take as long.
    password_hash = account.password_hash if account else security.dummy_hash()
    matches = security.password_matches(password_hash, password)
    if account is None or not matches or not account.is_active:
        return None
    token, csrf = security.create_token(
        account.id, account.msp_id, account.role, account.is_admin, account.password_hash
    )
    return signed_in(account, csrf), token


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
    session.rollback()  # no transaction while Argon2 works; nothing has been written yet
    password_hash = security.hash_password(new.password)
    user = User(
        organisation_id=admin.organisation_id,
        email=new.email,  # the model lower-cases it
        password_hash=password_hash,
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
    session.rollback()  # no transaction while Argon2 works; nothing has been written yet
    password_hash = security.hash_password(change.password) if change.password else None

    # One change at a time in an organisation: two admins who remove each other at the same
    # moment would otherwise both succeed and leave none. The lock lasts until the commit.
    session.execute(
        select(Organisation.id).where(Organisation.id == admin.organisation_id).with_for_update()
    )
    # Read again under the lock: another request may just have demoted or deactivated them.
    actor = find_account(session, User.id == admin.id)
    if actor is None or not actor.is_admin or not actor.is_active:
        raise ApiError(403, "FORBIDDEN", "only an admin may do this")

    user = session.get(User, user_id)
    # The same answer for no such user and for another organisation's.
    if user is None or user.organisation_id != admin.organisation_id:
        raise ApiError(404, "NOT_FOUND", "no such user")
    # So that an organisation cannot be left without an admin.
    if user.id == admin.id and (change.is_active is False or change.is_admin is False):
        raise ApiError(403, "OWN_ACCOUNT", "you cannot deactivate or demote yourself")

    if password_hash is not None:
        # Also ends the user's open sessions (app/api/deps.py).
        user.password_hash = password_hash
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
