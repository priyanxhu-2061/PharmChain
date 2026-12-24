"""Health, settings and the one error format."""

import uuid

import pytest
from conftest import make_user, private_pem
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import insert, text

from app.core import security
from app.core.config import get_settings
from app.core.db import get_engine
from app.core.errors import ApiError
from app.main import create_app
from app.models import User

SECRET = "very-secret-password"


class Login(BaseModel):
    email: str
    password: str


@pytest.fixture
def client(engine):  # the application looks for its pepper's check value at start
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


DATABASE_UNAVAILABLE = {"code": "DATABASE_UNAVAILABLE", "message": "the database does not answer"}


def test_a_refused_database_connection_gives_503(fresh_settings, monkeypatch, caplog, capfd):
    # Nothing listens on port 1.
    monkeypatch.setenv("DATABASE_URL", f"postgresql+psycopg://u:{SECRET}@127.0.0.1:1/none")
    client = TestClient(create_app(), raise_server_exceptions=False)
    response = client.post(
        "/api/v1/auth/login", json={"email": "someone@medishield.example", "password": SECRET}
    )
    assert (response.status_code, response.json()) == (503, DATABASE_UNAVAILABLE)
    assert "database connection" in caplog.text
    everything = response.text + caplog.text + "".join(capfd.readouterr())
    assert SECRET not in everything and "someone@" not in everything


@pytest.mark.parametrize(
    "statements, status, body",
    [
        # The server ends the connection in the middle of a request.
        (["SELECT pg_terminate_backend(pg_backend_pid())"], 503, DATABASE_UNAVAILABLE),
        # Errors of a database that does answer: an operational one and a data one.
        (["SET statement_timeout = 1", "SELECT pg_sleep(5)"], 500, None),
        (["SELECT 1 / 0"], 500, None),
    ],
)
def test_only_a_lost_connection_gives_503(engine, statements, status, body):
    app = create_app()

    @app.get("/test/sql")
    def run():
        with engine.connect() as connection:
            for statement in statements:
                connection.execute(text(statement))

    response = TestClient(app, raise_server_exceptions=False).get("/test/sql")
    assert response.status_code == status
    assert response.json() == (body or {"code": "INTERNAL", "message": "something went wrong"})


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
    assert str(stop.value).startswith("missing or invalid settings: DATABASE_URL")
    assert SECRET not in str(stop.value)
    # Nor in the chain of causes, which a traceback would print.
    assert stop.value.__suppress_context__


@pytest.mark.parametrize(
    "url",
    [
        f"postgresql://u:{SECRET}@127.0.0.1/db",
        f"postgresql+psycopg2://u:{SECRET}@127.0.0.1/db",
        f"sqlite:///{SECRET}",
    ],
)
def test_only_a_psycopg_database_url_is_accepted(fresh_settings, monkeypatch, url):
    monkeypatch.setenv("DATABASE_URL", url)
    with pytest.raises(SystemExit) as stop:
        create_app()
    message = str(stop.value)
    assert "DATABASE_URL" in message and "postgresql+psycopg://" in message
    assert SECRET not in message and "127.0.0.1" not in message


@pytest.fixture
def fresh_key():
    security.token_key.cache_clear()
    yield
    security.token_key.cache_clear()


def bad_key(tmp_path, kind: str) -> str:
    path = tmp_path / "key.pem"
    if kind == "another curve":
        path.write_bytes(private_pem(ec.SECP384R1()))
    elif kind == "not a key":
        path.write_text(SECRET)
    return str(path)  # "no file" leaves it missing


@pytest.mark.parametrize("kind", ["another curve", "not a key", "no file", "not set"])
def test_a_token_key_that_is_not_p256_stops_the_program(
    fresh_settings, fresh_key, monkeypatch, tmp_path, kind
):
    if kind == "not set":
        monkeypatch.delenv("TOKEN_PRIVATE_KEY_PATH")
    else:
        monkeypatch.setenv("TOKEN_PRIVATE_KEY_PATH", bad_key(tmp_path, kind))
    with pytest.raises(SystemExit) as stop:
        create_app()
    assert "TOKEN_PRIVATE_KEY_PATH" in str(stop.value)
    assert SECRET not in str(stop.value)
    assert stop.value.__suppress_context__ or stop.value.__context__ is None


def test_a_broken_constraint_gives_409_without_the_values(app, db, caplog, capfd):
    make_user(db, "taken@medishield.example")

    @app.post("/test/duplicate")
    def duplicate():
        make_user(db, "taken@medishield.example")

    response = TestClient(app, raise_server_exceptions=False).post("/test/duplicate")
    assert response.status_code == 409
    assert response.json() == {
        "code": "ALREADY_USED",
        "message": "this conflicts with what is already stored",
    }
    assert "uq_users_email" in caplog.text
    everything = response.text + caplog.text + "".join(capfd.readouterr())
    assert "taken@" not in everything and "$argon2" not in everything


@pytest.mark.parametrize(
    "values, named",
    [
        # A check, a missing value and a foreign key: none of these is the caller's doing.
        ({"email": "Secret@medishield.example"}, "ck_users_email_lower_case"),
        ({"email": "secret@medishield.example", "password_hash": None}, "password_hash"),
        (
            {"email": "secret@medishield.example", "organisation_id": uuid.uuid4()},
            "fk_users_organisation_id",
        ),
    ],
)
def test_any_other_broken_constraint_is_our_fault(app, db, caplog, capfd, values, named):
    existing = make_user(db, "first@medishield.example")
    row = {"organisation_id": existing.organisation_id, "password_hash": SECRET} | values

    @app.post("/test/broken")
    def broken():
        db.execute(insert(User.__table__).values(**row))

    response = TestClient(app, raise_server_exceptions=False).post("/test/broken")
    assert response.status_code == 500
    assert response.json() == {"code": "INTERNAL", "message": "something went wrong"}
    assert named in caplog.text
    everything = response.text + caplog.text + "".join(capfd.readouterr())
    assert SECRET not in everything and "@medishield" not in everything
