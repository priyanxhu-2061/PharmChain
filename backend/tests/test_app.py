"""Health, settings and the one error format."""

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.db import get_engine
from app.core.errors import ApiError
from app.main import create_app

SECRET = "very-secret-password"


class Login(BaseModel):
    email: str
    password: str


@pytest.fixture
def client():
    app = create_app()

    # Routes that exist only in this test, to reach each kind of error.
    @app.post("/test/login")
    def login(body: Login):
        raise ApiError(401, "BAD_LOGIN", "wrong email or password")

    @app.get("/test/crash")
    def crash():
        raise RuntimeError(SECRET)

    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def fresh_settings():
    """Lets a test change the environment; the real settings return afterwards."""
    get_settings.cache_clear()
    get_engine.cache_clear()
    yield
    get_settings.cache_clear()
    get_engine.cache_clear()


def test_health_answers_200_with_the_database(engine, client):
    response = client.get("/api/v1/health")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_health_answers_503_without_the_database(fresh_settings, monkeypatch, client):
    # Nothing listens on port 1.
    monkeypatch.setenv("DATABASE_URL", f"postgresql+psycopg://u:{SECRET}@127.0.0.1:1/none")
    # The client has already read the test database's address.
    get_settings.cache_clear()
    get_engine.cache_clear()
    response = client.get("/api/v1/health")
    assert response.status_code == 503
    assert response.json() == {
        "code": "DATABASE_UNAVAILABLE",
        "message": "the database does not answer",
    }


@pytest.mark.parametrize(
    "request_args, status, code",
    [
        ({"method": "GET", "url": "/nowhere"}, 404, "NOT_FOUND"),
        ({"method": "DELETE", "url": "/api/v1/health"}, 405, "METHOD_NOT_ALLOWED"),
        # A missing field, a wrong type, a body that is not JSON, and not even text.
        ({"method": "POST", "url": "/test/login", "json": {"password": SECRET}}, 400,
         "INVALID_INPUT"),
        ({"method": "POST", "url": "/test/login", "json": {"email": 1, "password": [SECRET]}}, 400,
         "INVALID_INPUT"),
        ({"method": "POST", "url": "/test/login", "content": f"{{{SECRET}",
          "headers": {"content-type": "application/json"}}, 400, "INVALID_INPUT"),
        ({"method": "POST", "url": "/test/login", "content": b"\xff" + SECRET.encode(),
          "headers": {"content-type": "application/json"}}, 400, "INVALID_INPUT"),
        ({"method": "POST", "url": "/test/login", "json": {"email": "a", "password": SECRET}}, 401,
         "BAD_LOGIN"),
        ({"method": "GET", "url": "/test/crash"}, 500, "INTERNAL"),
    ],
)  # fmt: skip
def test_every_error_has_one_format_and_repeats_nothing(client, request_args, status, code):
    response = client.request(**request_args)
    assert response.status_code == status
    assert set(response.json()) == {"code", "message"}
    assert response.json()["code"] == code
    assert SECRET not in response.text


@pytest.mark.parametrize("value", [None, "", f"not a url {SECRET}"])
def test_a_bad_setting_stops_the_program_with_its_name_only(fresh_settings, monkeypatch, value):
    if value is None:
        monkeypatch.delenv("DATABASE_URL")
    else:
        monkeypatch.setenv("DATABASE_URL", value)
    with pytest.raises(SystemExit) as stop:
        create_app()
    assert str(stop.value) == "missing or invalid settings: DATABASE_URL"
    # Nor in the chain of causes, which a traceback would print.
    assert stop.value.__suppress_context__
