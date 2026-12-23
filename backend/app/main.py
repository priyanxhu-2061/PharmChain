"""The application. Start it with: uvicorn --factory app.main:create_app --no-proxy-headers

Without that flag, uvicorn takes a caller's address from X-Forwarded-For on local connections,
and the count of failed logins goes by the address.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api import auth, batches, medicines, organisations, users
from app.core import security
from app.core.db import get_engine, get_session
from app.core.errors import ApiError, add_error_handlers
from app.services.gateway import GatewayClient

router = APIRouter(prefix="/api/v1")


@router.get("/health")
def health(session: Annotated[Session, Depends(get_session)]) -> dict[str, str]:
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise ApiError(503, "DATABASE_UNAVAILABLE", "the database does not answer") from None
    return {"status": "ok"}


def create_app() -> FastAPI:
    # Read now, so that a missing setting stops the program at start and not at a request.
    get_engine()
    security.token_key()
    security.dummy_hash()  # made now, so that the first unknown email is not slower
    app = FastAPI(title="MediShield API")
    app.state.login_attempts = security.LoginAttempts()
    app.state.gateway = GatewayClient()
    add_error_handlers(app)
    routers = [auth, users, organisations, medicines, batches]
    for each in [router, *(module.router for module in routers)]:
        app.include_router(each)
    return app
