"""Every error leaves the API as {"code": "...", "message": "..."}."""

import logging
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg import OperationalError
from psycopg.errors import UniqueViolation
from sqlalchemy.exc import DBAPIError, IntegrityError
from starlette.exceptions import HTTPException

log = logging.getLogger(__name__)


class ApiError(Exception):
    """Raised by our own code. The message must never contain what the caller sent."""

    def __init__(self, status: int, code: str, message: str, headers=None) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.headers = status, code, message, headers


def reply(status: int, code: str, message: str, headers=None) -> JSONResponse:
    # No cache may keep an error and give it to a later request.
    headers = {"Cache-Control": "no-store", **(headers or {})}
    return JSONResponse({"code": code, "message": message}, status, headers)


def connection_failed(error: DBAPIError) -> bool:
    """Whether the database could not be reached, or the connection to it was lost."""
    if error.connection_invalidated:
        return True
    # A connection that was never made has no SQLSTATE; class 08 is "connection exception".
    state = getattr(error.orig, "sqlstate", None)
    return isinstance(error.orig, OperationalError) and (state is None or state.startswith("08"))


def invalid_input(headers=None) -> JSONResponse:
    # A fixed text: FastAPI's details repeat the body, and a password may be in it.
    return reply(400, "INVALID_INPUT", "the request is not valid", headers)


def add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    def our_error(request: Request, error: ApiError) -> JSONResponse:
        return reply(error.status, error.code, error.message, error.headers)

    # PostgreSQL's own message quotes the row, so only a constraint or column name is logged.
    @app.exception_handler(IntegrityError)
    def broken_rule(request: Request, error: IntegrityError) -> JSONResponse:
        diag = error.orig.diag
        # Only a taken value is the caller's doing. Anything else is a bug of ours.
        if isinstance(error.orig, UniqueViolation):
            log.warning("refused by constraint %s", diag.constraint_name)
            return reply(409, "ALREADY_USED", "this conflicts with what is already stored")
        log.error("the database refused a row: %s", diag.constraint_name or diag.column_name)
        return reply(500, "INTERNAL", "something went wrong")

    @app.exception_handler(DBAPIError)
    def database_error(request: Request, error: DBAPIError) -> JSONResponse:
        if not connection_failed(error):
            raise error  # handled as any other crash, and logged
        # The class name only: the driver's message can quote addresses and names.
        log.error("database connection lost or refused: %s", type(error.orig).__name__)
        return reply(503, "DATABASE_UNAVAILABLE", "the database does not answer")

    @app.exception_handler(RequestValidationError)
    def bad_request(request: Request, error: RequestValidationError) -> JSONResponse:
        return invalid_input()

    # Unknown paths, wrong methods and bodies that cannot be read.
    @app.exception_handler(HTTPException)
    def http_error(request: Request, error: HTTPException) -> JSONResponse:
        if error.status_code == 400:
            return invalid_input(error.headers)
        status = HTTPStatus(error.status_code)
        # The standard name of the status, never error.detail.
        return reply(status, status.name, status.phrase.lower(), error.headers)

    # Anything unforeseen. The server still logs the cause.
    @app.exception_handler(Exception)
    def crash(request: Request, error: Exception) -> JSONResponse:
        return reply(500, "INTERNAL", "something went wrong")
