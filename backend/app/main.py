"""The application. Start it with: uvicorn --factory app.main:create_app --no-proxy-headers

Without that flag, uvicorn takes a caller's address from X-Forwarded-For on local connections,
and the count of failed logins goes by the address.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.api import (
    alerts,
    auth,
    batches,
    investigations,
    medicines,
    organisations,
    recalls,
    sales,
    shipments,
    units,
    users,
    verify,
)
from app.core import codes, security
from app.core.db import get_engine, get_session
from app.core.errors import ApiError, add_error_handlers, connection_failed
from app.services.gateway import GatewayClient
from app.services.units import checked_pepper

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")


@router.get("/health")
def health(session: Annotated[Session, Depends(get_session)]) -> dict[str, str]:
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise ApiError(503, "DATABASE_UNAVAILABLE", "the database does not answer") from None
    return {"status": "ok"}


def check_pepper() -> None:
    codes.pepper()
    try:
        with Session(get_engine()) as session:
            checked_pepper(session)
    except ApiError:
        raise SystemExit(
            "missing or invalid settings: PEPPER_PATH (not the pepper of this database)"
        ) from None
    except DBAPIError as error:
        if not connection_failed(error):
            raise
        # The API starts without its database too. Every registration of units checks again.
        log.warning("the pepper is not checked yet: the database does not answer")


def new_app() -> FastAPI:
    """The application with its title and routes, and nothing that needs a setting. app.openapi
    describes this one."""
    app = FastAPI(title="MediShield API")
    routers = [
        auth, users, organisations, medicines, batches, units, shipments, sales, recalls, verify,
        alerts, investigations,
    ]  # fmt: skip
    for each in [router, *(module.router for module in routers)]:
        app.include_router(each)
    return app


def create_app() -> FastAPI:
    # Read now, so that a missing setting stops the program at start and not at a request.
    get_engine()
    security.token_key()
    security.dummy_hash()  # made now, so that the first unknown email is not slower
    check_pepper()
    app = new_app()
    app.state.login_attempts = security.LoginAttempts()
    app.state.gateway = GatewayClient()
    add_error_handlers(app)
    return app
