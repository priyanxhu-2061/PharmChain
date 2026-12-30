"""Tests use a real PostgreSQL, because its constraints are part of what is tested."""

import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from argon2 import PasswordHasher
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core import codes, security
from app.core.config import get_settings
from app.core.db import get_session
from app.main import create_app
from app.models import Organisation, Role, User
from app.services.gateway import URLS, GatewayClient

BACKEND = Path(__file__).parents[1]

# The throwaway database of compose.yaml's "test" profile. Set here, over anything in the
# environment, so that the tests can never reach the application database.
TEST_DATABASE_URL = "postgresql+psycopg://postgres@127.0.0.1:5433/medishield_test"
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

NOT_RUNNING = """The test database is not running. Start it from the project folder with:
  APP_UID=$(id -u) APP_GID=$(id -g) docker compose --profile test up -d --wait db-test"""


@pytest.fixture(scope="session")
def alembic_config() -> Config:
    return Config(BACKEND / "alembic.ini")


@pytest.fixture(scope="session")
def engine(alembic_config):
    """The test database, emptied and then built by the migrations."""
    engine = create_engine(TEST_DATABASE_URL, connect_args={"connect_timeout": 3})
    running = True
    try:
        with engine.begin() as connection:
            # Also removes whatever an interrupted or older run left behind.
            connection.execute(text("DROP SCHEMA public CASCADE"))
            connection.execute(text("CREATE SCHEMA public"))
    except OperationalError:
        running = False
    if not running:  # outside "except", so that the message is not buried under a traceback
        pytest.fail(NOT_RUNNING, pytrace=False)
    command.upgrade(alembic_config, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    """A session whose changes are all rolled back after the test, commits included."""
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()


PASSWORD = "correct-horse-battery"
# Kept before the tests swap in a cheap one, so that the real settings can be checked.
PRODUCTION_HASHER = security.hasher


def private_pem(curve: ec.EllipticCurve) -> bytes:
    return ec.generate_private_key(curve).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


@pytest.fixture(scope="session", autouse=True)
def token_key(tmp_path_factory):
    """A fresh signing key for this run. The real one in secrets/ is never read."""
    path = tmp_path_factory.mktemp("keys") / "token-private.pem"
    path.write_bytes(private_pem(ec.SECP256R1()))
    os.environ["TOKEN_PRIVATE_KEY_PATH"] = str(path)
    get_settings.cache_clear()
    security.token_key.cache_clear()
    return path


@pytest.fixture(scope="session", autouse=True)
def pepper(tmp_path_factory):
    """A fake pepper for this run. The real one in secrets/ is never read."""
    path = tmp_path_factory.mktemp("pepper") / "pepper"
    path.write_bytes(b"an-obviously-fake-pepper-for-this-test-run\n")
    os.environ["PEPPER_PATH"] = str(path)
    get_settings.cache_clear()
    codes.pepper.cache_clear()
    return path


@pytest.fixture(autouse=True)
def cheap_passwords(monkeypatch):
    # Argon2 is slow on purpose; test_auth.py checks the settings used in production.
    monkeypatch.setattr(
        security, "hasher", PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    )
    security.dummy_hash.cache_clear()
    yield
    security.dummy_hash.cache_clear()


@pytest.fixture
def app(db):
    app = create_app()

    def session_for_request():
        try:
            yield db
        finally:
            db.rollback()  # as in get_session: what a request did not commit is gone

    app.dependency_overrides[get_session] = session_for_request
    return app


def browser(app) -> TestClient:
    # https, because a browser sends a Secure cookie over nothing else.
    return TestClient(app, base_url="https://testserver")


@pytest.fixture
def client(app):
    return browser(app)


def make_user(
    db, email: str, msp_id: str = "ManufacturerMSP", role: str = "MANUFACTURER", **fields
) -> User:
    """A committed user, and their organisation if it is not there yet."""
    organisation = db.scalar(select(Organisation).where(Organisation.msp_id == msp_id))
    if organisation is None:
        organisation = Organisation(
            name=msp_id,
            role_id=db.scalar(select(Role.id).where(Role.name == role)),
            msp_id=msp_id,
            licence_no=f"LIC-{msp_id}",
            address="1 Example Road",
            contact_email="contact@medishield.example",
        )
        db.add(organisation)
        db.flush()  # the models have no relationship(), so the parent goes first
    user = User(
        organisation_id=organisation.id,
        email=email,
        password_hash=security.hasher.hash(PASSWORD),
        **fields,
    )
    db.add(user)
    db.commit()
    return user


def log_in(client: TestClient, email: str, password: str = PASSWORD):
    """Logs in and puts the CSRF token on every later request of this client."""
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    if response.status_code == 200:
        client.headers["X-CSRF-Token"] = response.json()["csrfToken"]
    return response


def statements_run(db, action: Callable[[], object]) -> int:
    """How many statements the database is asked while action runs."""
    statements = []

    def count(*args):
        statements.append(args[2])

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", count)
    try:
        action()
    finally:
        event.remove(engine, "before_cursor_execute", count)
    return len(statements)


# How a Call names a request for signed labels.
SIGN = "labels/sign"


@dataclass
class Call:
    msp_id: str
    operation: str
    args: dict
    token: str
    # The whole request: header values and body.
    sent: str


class FakeLedger:
    """Stands for the four gateways. Every write succeeds unless a test sets "answer"."""

    def __init__(self) -> None:
        self.calls: list[Call] = []
        # Takes a Call and returns a response or raises an httpx error.
        self.answer: Callable[[Call], httpx.Response] = self.succeed

    def succeed(self, call: Call) -> httpx.Response:
        if call.operation == SIGN:
            signed = [f"payload-of-{label['unitId']}.signature" for label in call.args["labels"]]
            return httpx.Response(200, json={"signed": signed})
        if call.operation.startswith("Get"):
            return httpx.Response(200, json={"result": {"status": "APPROVED"}, "txId": None})
        return httpx.Response(200, json={"result": None, "txId": f"tx-{len(self.calls)}"})

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = f"{request.url.scheme}://{request.url.host}:{request.url.port}"
        call = Call(
            msp_id=next(msp_id for msp_id, base in URLS.items() if base == url),
            operation=request.url.path.removeprefix("/operations/").removeprefix("/"),
            args=json.loads(request.content or b"{}"),
            token=request.headers["authorization"].removeprefix("Bearer "),
            sent=f"{request.url}\n{list(request.headers.values())}\n{request.content.decode()}",
        )
        self.calls.append(call)
        return self.answer(call)

    def client(self) -> GatewayClient:
        return GatewayClient(transport=httpx.MockTransport(self))


def refusal(status: int, code: str, **more) -> Callable[[Call], httpx.Response]:
    """An "answer" for FakeLedger."""
    body = {"code": code, "message": f"the contract says {code}", **more}
    return lambda call: httpx.Response(status, json=body)


@pytest.fixture
def ledger(app):
    fake = FakeLedger()
    app.state.gateway = fake.client()
    return fake


# Every table that the application writes, except pepper_versions: its row stays true for the
# whole run.
EMPTY_THE_TABLES = text(
    "TRUNCATE audit_logs, blockchain_transactions, medicine_batches, medicines, users,"
    " organisations, unit_groups, medicine_units, scratch_verifiers, shipments, shipment_items,"
    " sales, recalls, redemptions, scan_records, suspicious_activities, investigations"
)


@pytest.fixture
def live(engine):
    """The application with sessions and pooled connections of its own, as in production.
    What it commits is really committed, so the tables are emptied afterwards."""
    app = create_app()
    fake = FakeLedger()
    app.state.gateway = fake.client()
    with Session(engine) as session:
        yield app, fake, session
    with engine.begin() as connection:
        connection.execute(EMPTY_THE_TABLES)


@pytest.fixture
def without_docker(tmp_path):
    """Runs app.sh where Docker does not answer. Also gives whether it was asked."""
    asked = tmp_path / "asked"
    fake = tmp_path / "bin" / "docker"
    fake.parent.mkdir()
    fake.write_text(f"#!/bin/sh\ntouch '{asked}'\nexit 1\n")
    fake.chmod(0o755)
    path = f"{fake.parent}:{os.environ['PATH']}"
    kept = {name: value for name, value in os.environ.items() if not name.startswith("UI_")}

    def run(*arguments: str) -> tuple[subprocess.CompletedProcess, bool]:
        done = subprocess.run(
            ["bash", BACKEND.parent / "app.sh", *arguments], env=kept | {"PATH": path},
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
        )  # fmt: skip
        return done, asked.exists()

    return run
