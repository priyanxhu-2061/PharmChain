"""The database connection and the session each request uses."""

import logging
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.core.config import get_settings

log = logging.getLogger(__name__)


@lru_cache
def get_engine() -> Engine:
    """One engine, and so one pool of connections, for the whole process."""
    return create_engine(
        get_settings().url(),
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


def let_go(session: Session, error: Exception, what: str) -> None:
    """After an error that the caller goes on without: logs it, and leaves the session usable."""
    log_fault(error, what)
    end(session)


def log_fault(error: Exception, what: str) -> None:
    # Never the message: it can quote the row.
    state = getattr(getattr(error, "orig", None), "sqlstate", None) or "no SQLSTATE"
    log.error("%s: %s (%s)", what, type(error).__name__, state)


def end(session: Session) -> None:
    """Ends a transaction with nothing to keep, even if its connection is lost."""
    try:
        session.rollback()
    except Exception:
        # The connection is gone. Without this, closing the session would try it once more.
        session.invalidate()
