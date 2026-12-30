"""For measure.py: judging a pack with the application's own function, in a database of its own on
the server for the backend tests. The real database is never asked.
"""

import logging
import os
import uuid
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import date, timedelta

from alembic import command
from alembic.config import Config
from measure_machine import ROOT
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    BlockchainTransaction,
    Medicine,
    MedicineBatch,
    MedicineUnit,
    Organisation,
    Role,
    Sale,
    UnitGroup,
    User,
)
from app.services import alerts

TEST_SERVER = "postgresql+psycopg://postgres@127.0.0.1:5433"
OWN_DATABASE = "medishield_measure"


class Judge:
    def __init__(self, session: Session, packs: dict[int, uuid.UUID]) -> None:
        self.session, self.packs = session, packs
        self.errors = 0

    def judge(self, checks: int) -> str | None:
        """With all that belongs to it: the lock, the reading, the score, and the commit."""
        errors = self.errors
        alerts.after_check(self.session, self.packs[checks])
        return None if self.errors == errors else "not judged"


def maintenance(statement: str) -> None:
    engine = create_engine(
        f"{TEST_SERVER}/medishield_test", isolation_level="AUTOCOMMIT",
        connect_args={"connect_timeout": 3},
    )  # fmt: skip
    try:
        with engine.connect() as connection:
            connection.execute(text(statement))
    finally:
        engine.dispose()


def add_packs(session: Session, numbers: Iterable[int]) -> dict[int, uuid.UUID]:
    """A sold pack for each number of checks, all of one device and an hour apart."""
    role = session.scalar(select(Role.id).where(Role.name == "PHARMACY"))
    organisation = Organisation(
        name="Measured", role_id=role, msp_id="PharmacyMSP", licence_no="L", address="A",
        contact_email="contact@medishield.example",
    )  # fmt: skip
    session.add(organisation)
    session.flush()
    user = User(organisation_id=organisation.id, email="u@medishield.example", password_hash="none")
    medicine = Medicine(
        manufacturer_id=organisation.id, code="PERF", brand_name="B", generic_name="G",
        strength="S", dosage_form="D",
    )  # fmt: skip
    session.add_all([user, medicine])
    session.flush()
    batch = MedicineBatch(
        medicine_id=medicine.id, batch_no="PERF", manufacture_date=date(2026, 1, 1),
        expiry_date=date(2036, 1, 1), data_hash="0" * 64,
    )  # fmt: skip
    session.add(batch)
    session.flush()
    group = UnitGroup(batch_id=batch.id, created_by=user.id, size=3)
    session.add(group)
    session.flush()
    packs = {}
    for checks in numbers:
        unit = MedicineUnit(
            unit_code=f"PERF{checks}", batch_id=batch.id, group_id=group.id, data_hash="0" * 64,
            owner_id_cache=organisation.id, status_cache="SOLD",
        )  # fmt: skip
        transaction = BlockchainTransaction(
            function_name="RecordSale", entity_type="medicine_unit", entity_id=unit.unit_code,
            idempotency_key=uuid.uuid4(), request_hash="0" * 64, status="COMMITTED",
        )  # fmt: skip
        session.add_all([unit, transaction])
        session.flush()
        sold_at = func.now() - timedelta(hours=checks + 1)
        session.add(
            Sale(id=transaction.id, unit_id=unit.id, pharmacy_id=organisation.id, sold_by=user.id,
                 sold_at=sold_at)
        )  # fmt: skip
        session.execute(
            text("""
                INSERT INTO scan_records (unit_id, submitted_code, device_hash, stage, code_result,
                                          result, reference, scanned_at)
                SELECT :unit, :code, repeat('a', 64), 'SCAN', 'NONE', 'READY',
                       lpad(to_hex(:checks * 1000 + n), 8, '0'), now() - n * interval '1 hour'
                FROM generate_series(1, :checks) AS n"""),
            {"unit": unit.id, "code": unit.unit_code, "checks": checks},
        )
        packs[checks] = unit.id
    session.commit()
    # As autovacuum does in time.
    session.execute(text("ANALYZE"))
    session.commit()
    return packs


@contextmanager
def judging_database(numbers: Iterable[int]) -> Iterator[Judge]:
    """A database of its own on the server for the backend tests, which is removed again."""
    remove = f"DROP DATABASE IF EXISTS {OWN_DATABASE} WITH (FORCE)"
    maintenance(remove)
    maintenance(f"CREATE DATABASE {OWN_DATABASE}")
    earlier = os.environ.get("DATABASE_URL")
    address = f"{TEST_SERVER}/{OWN_DATABASE}"
    engine = create_engine(address, hide_parameters=True)
    log, counter = logging.getLogger("app"), logging.Handler(logging.ERROR)
    try:
        # The migrations ask the application's settings where the database is.
        os.environ["DATABASE_URL"] = address
        get_settings.cache_clear()
        command.upgrade(Config(ROOT / "backend" / "alembic.ini"), "head")
        with Session(engine) as session:
            judge = Judge(session, add_packs(session, numbers))

            def count(record: logging.LogRecord) -> None:
                judge.errors += 1

            counter.emit = count
            log.addHandler(counter)
            yield judge
    finally:
        log.removeHandler(counter)
        engine.dispose()
        if earlier is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = earlier
        get_settings.cache_clear()
        maintenance(remove)
