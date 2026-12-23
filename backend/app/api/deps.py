"""Who is asking. A route that depends on these is also protected against CSRF."""

import hmac
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated

from fastapi import Cookie, Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import security
from app.core.db import get_session
from app.core.errors import ApiError
from app.models import Organisation, Role, User

COOKIE = "medishield_session"
# These methods change nothing, so they need no CSRF header.
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

DbSession = Annotated[Session, Depends(get_session)]


@dataclass(frozen=True)
class CurrentUser:
    id: uuid.UUID
    organisation_id: uuid.UUID
    email: str
    msp_id: str
    role: str
    is_admin: bool
    # Passed on to the gateway. Left out when the object is printed.
    token: str = field(repr=False)
    csrf: str = field(repr=False)


def current_user(
    request: Request,
    session: DbSession,
    token: Annotated[str | None, Cookie(alias=COOKIE)] = None,
    csrf_header: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
) -> CurrentUser:
    refused = ApiError(401, "NOT_AUTHENTICATED", "please log in")
    claims = security.read_token(token) if token else None
    if claims is None:
        raise refused
    try:
        user_id = uuid.UUID(claims["sub"])
    except ValueError:
        raise refused from None

    # Read on every request, so that a deactivation or demotion counts at once.
    row = session.execute(
        select(User, Organisation.msp_id, Role.name)
        .join(Organisation, Organisation.id == User.organisation_id)
        .join(Role, Role.id == Organisation.role_id)
        .where(User.id == user_id)
    ).one_or_none()
    if row is None:
        raise refused
    user, msp_id, role = row
    # The end of jti ties the token to the password it was issued for.
    if not user.is_active or not claims["jti"].endswith(
        "." + security.password_mark(user.password_hash)
    ):
        raise refused

    if request.method not in SAFE_METHODS and not hmac.compare_digest(
        (csrf_header or "").encode(), claims["csrf"].encode()
    ):
        raise ApiError(403, "CSRF_FAILED", "the X-CSRF-Token header is missing or wrong")

    return CurrentUser(
        user.id, user.organisation_id, user.email, msp_id, role, user.is_admin,
        token, claims["csrf"],
    )  # fmt: skip


SignedIn = Annotated[CurrentUser, Depends(current_user)]


def require_role(*roles: str) -> Callable[..., CurrentUser]:
    """Use as Depends(require_role("MANUFACTURER"))."""

    def check(user: SignedIn) -> CurrentUser:
        if user.role not in roles:
            raise ApiError(403, "FORBIDDEN", "your organisation may not do this")
        return user

    return check


def require_admin(user: SignedIn) -> CurrentUser:
    if not user.is_admin:
        raise ApiError(403, "FORBIDDEN", "only an admin may do this")
    return user


Admin = Annotated[CurrentUser, Depends(require_admin)]
