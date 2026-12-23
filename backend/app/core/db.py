"""The database connection and the session each request uses."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    """One engine, and so one pool of connections, for the whole process."""
    return create_engine(
        get_settings().database_url.get_secret_value(),
        # Replaces a connection that a database restart has closed.
        pool_pre_ping=True,
        # Gives up on an unreachable database instead of hanging the request.
        connect_args={"connect_timeout": 3},
        # Error messages and logs must not show the values of a query.
        hide_parameters=True,
    )


def get_session() -> Iterator[Session]:
    """For FastAPI's Depends. What is not committed is rolled back at the end."""
    with Session(get_engine()) as session:
        yield session
