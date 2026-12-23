"""The application. Start it with: uvicorn --factory app.main:create_app"""

from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.db import get_engine, get_session
from app.core.errors import ApiError, add_error_handlers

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
    app = FastAPI(title="MediShield API")
    add_error_handlers(app)
    app.include_router(router)
    return app
