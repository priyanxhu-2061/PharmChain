"""Tests use a real PostgreSQL, because its constraints are part of what is tested."""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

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
