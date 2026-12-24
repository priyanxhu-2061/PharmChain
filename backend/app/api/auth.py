"""Log in, log out, and who am I."""

from fastapi import APIRouter, Request, Response

from app.api.deps import COOKIE, DbSession, SignedIn
from app.core import security
from app.core.errors import ApiError
from app.schemas.auth import LoginRequest, SessionOut, UserOut
from app.services.users import CurrentUser, check_login

router = APIRouter(prefix="/api/v1/auth")

# No setting turns Secure off.
COOKIE_FLAGS = {"httponly": True, "secure": True, "samesite": "strict"}


def session_body(user: CurrentUser) -> SessionOut:
    # Only an active user gets this far.
    return SessionOut(
        user=UserOut(
            id=user.id,
            email=user.email,
            organisation_id=user.organisation_id,
            msp_id=user.msp_id,
            role=user.role,
            is_admin=user.is_admin,
            is_active=True,
        ),
        csrf_token=user.csrf,
    )


# The one change that needs no CSRF header: there is no session yet.
@router.post("/login")
def login(
    body: LoginRequest, request: Request, response: Response, session: DbSession
) -> SessionOut:
    attempts: security.LoginAttempts = request.app.state.login_attempts
    # The address of the connection itself.
    address = request.client.host if request.client else ""
    email = body.email.lower()

    wait = attempts.count(address, email)
    if wait:
        raise ApiError(
            429, "TOO_MANY_ATTEMPTS", "too many failed logins, try later",
            {"Retry-After": str(wait)},
        )  # fmt: skip
    try:
        login = check_login(session, email, body.password)
    except Exception:
        # For example the database is down. Nobody must be locked out for that.
        attempts.withdraw(address, email)
        raise
    if login is None:
        raise ApiError(401, "BAD_CREDENTIALS", "wrong email or password")
    attempts.clear(address, email)

    user, token = login
    response.set_cookie(
        COOKIE, token, max_age=int(security.LIFETIME.total_seconds()), **COOKIE_FLAGS
    )
    return session_body(user)


@router.get("/me")
def me(user: SignedIn) -> SessionOut:
    return session_body(user)


@router.post("/logout", status_code=204)
def logout(user: SignedIn, response: Response) -> None:
    # A copy of the token keeps working until it expires, at most 15 minutes.
    response.delete_cookie(COOKIE, **COOKIE_FLAGS)
