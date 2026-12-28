"""Brings the database up to date: python -m app.migrate

It runs as the owner of the database, in a container of its own that app.sh starts and removes.
It applies the migrations, then makes the role that the API, seed and reconcile connect as. That
role reads and writes rows, as far as the application needs, and can create, alter or drop nothing.
Running it again changes nothing.
"""

from pathlib import Path

from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import Connection, create_engine, pool, text

from app.core.config import get_settings, read_password

ROLE = "medishield_app"

# What the application does with each table. A new table needs a line here, or the API cannot
# use it (tests/test_migrate.py).
GRANTS = {
    "roles": "SELECT",
    # UPDATE: "SELECT ... FOR UPDATE", the lock in services/users.py, needs it.
    "organisations": "SELECT, INSERT, UPDATE",
    "users": "SELECT, INSERT, UPDATE",
    "medicines": "SELECT, INSERT",
    # DELETE: a batch that the ledger refused is removed. UPDATE: only the lock of
    # services/ledger.py, never the record whose hash is on the ledger.
    "medicine_batches": "SELECT, INSERT, DELETE, UPDATE (pending_tx_id)",
    "blockchain_transactions": "SELECT, INSERT, UPDATE",
    # Entries are added and read, never changed or removed.
    "audit_logs": "SELECT, INSERT",
    # DELETE on these three: a group that the ledger refused is removed.
    "unit_groups": "SELECT, INSERT, DELETE",
    # UPDATE: only what follows the ledger, never the code or the hash.
    "medicine_units": "SELECT, INSERT, DELETE,"
    " UPDATE (synced_at, pending_tx_id, owner_id_cache, status_cache)",
    # No verifier is changed. It is read to recalculate a unit's hash (services/units.py) and
    # is never sent out. Finding the rows to delete needs the column unit_id.
    "scratch_verifiers": "SELECT (unit_id, verifier), INSERT, DELETE",
    "pepper_versions": "SELECT, INSERT",
    # DELETE on these two: a shipment that the ledger refused is removed. UPDATE: only the
    # decision, never who sends what to whom.
    "shipments": "SELECT, INSERT, DELETE, UPDATE (status, decided_at, decision_reason)",
    "shipment_items": "SELECT, INSERT, DELETE",
    # DELETE: a sale that the ledger refused is removed. A sale is never changed.
    "sales": "SELECT, INSERT, DELETE",
    # DELETE: a request that the ledger refused is removed. UPDATE: only the decision, never
    # the batch or what was asked.
    "recalls": "SELECT, INSERT, DELETE, UPDATE (status, decided_at, decision_reason)",
    # DELETE: a redemption that the ledger refused is removed. It is never changed.
    "redemptions": "SELECT, INSERT, DELETE",
    # Checks are added and read, never changed or removed.
    "scan_records": "SELECT, INSERT",
    # Neither an alert nor a case is ever removed. UPDATE: what later checks and the case change,
    # never the pack, the rule or the first time.
    "suspicious_activities": "SELECT, INSERT,"
    " UPDATE (times, last_seen_at, evidence, anomaly_score, model_version, investigation_id)",
    # UPDATE: only the closing, never who opened it or for which pack.
    "investigations": "SELECT, INSERT, UPDATE (status, decision, notes, closed_by, closed_at)",
}


def make_role(connection: Connection, password: str) -> None:
    def run(statement: str, **parts: sql.Composable) -> None:
        raw = connection.connection.dbapi_connection
        connection.exec_driver_sql(sql.SQL(statement).format(**parts).as_string(raw))

    role = sql.Identifier(ROLE)
    exists = text("SELECT 1 FROM pg_roles WHERE rolname = :name")
    if connection.scalar(exists, {"name": ROLE}) is None:
        run("CREATE ROLE {role}", role=role)
    # PostgreSQL gets the SCRAM verifier, made here, so the password is in no statement and
    # in none of the server's logs.
    pgconn = connection.connection.dbapi_connection.pgconn
    verifier = pgconn.encrypt_password(password.encode(), ROLE.encode(), b"scram-sha-256")
    run(
        "ALTER ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
        " PASSWORD {verifier}",
        role=role,
        verifier=sql.Literal(verifier.decode()),
    )

    # Every role may connect to these and make temporary tables there, unless that is taken away.
    database = connection.scalar(text("SELECT current_database()"))
    for name in (database, "postgres", "template1"):
        run("REVOKE ALL ON DATABASE {database} FROM PUBLIC", database=sql.Identifier(name))
    run("GRANT CONNECT ON DATABASE {database} TO {role}",
        database=sql.Identifier(database), role=role)  # fmt: skip
    run("GRANT USAGE ON SCHEMA public TO {role}", role=role)
    # Taken away first, so that a privilege removed from the list above goes too.
    run("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {role}", role=role)
    for table, privileges in GRANTS.items():
        run("GRANT {privileges} ON {table} TO {role}",
            privileges=sql.SQL(privileges), table=sql.Identifier(table), role=role)  # fmt: skip


def main() -> None:
    settings = get_settings()
    # Read first, so that a missing file stops before anything is changed.
    password = read_password(settings.app_database_password_file, "APP_DATABASE_PASSWORD_FILE")
    command.upgrade(Config(Path(__file__).parents[1] / "alembic.ini"), "head")
    engine = create_engine(settings.url(), poolclass=pool.NullPool, hide_parameters=True)
    # One transaction: the API, if it is running, never sees the role half set up.
    with engine.begin() as connection:
        make_role(connection, password)
    print("The database is up to date.")


if __name__ == "__main__":
    main()
