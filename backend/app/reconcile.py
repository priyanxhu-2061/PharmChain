"""Settles old PENDING transactions by asking the ledger: python -m app.reconcile

A row stays PENDING when nobody learned the outcome of a write. This command looks on the
ledger, which wins any disagreement, and prints what it did, with IDs only. It ends with 1 if
something is left that needs attention.

No user is signed in, so it signs a token of its own for the organisation that sent the
transaction. The API can do this because it holds the signing key. That is the trust limit of
design section 4.1: whoever controls the API could act as any organisation.
"""

import uuid
from datetime import timedelta

from sqlalchemy import Row, func, select
from sqlalchemy.orm import Session

from app.core import security
from app.core.db import get_engine
from app.models import BlockchainTransaction, Medicine, MedicineBatch, Organisation, Role
from app.services import ledger
from app.services.gateway import GatewayClient, LedgerRefused, LedgerUnavailable

# Younger rows may belong to requests that are still waiting for the gateway (at most 2 minutes).
MIN_AGE = timedelta(minutes=5)
# The status an organisation has if the change was made.
EXPECTED = {"ApproveOrganisation": "APPROVED", "SuspendOrganisation": "SUSPENDED"}


def old_pending(session: Session) -> list[Row]:
    return session.execute(
        select(
            BlockchainTransaction.id,
            BlockchainTransaction.function_name,
            BlockchainTransaction.entity_type,
            BlockchainTransaction.entity_id,
        )
        .where(
            BlockchainTransaction.status == "PENDING",
            BlockchainTransaction.created_at < func.now() - MIN_AGE,
        )
        .order_by(BlockchainTransaction.created_at)
    ).all()


def read(gateway: GatewayClient, sender: Row, operation: str, args: dict) -> dict:
    token = security.create_service_token(sender.msp_id, sender.role)
    return gateway.call(sender.msp_id, token, operation, args).result


def check_batch(session: Session, gateway: GatewayClient, row: Row) -> str:
    """Returns COMMITTED, FAILED or MISMATCH."""
    batch_id = uuid.UUID(row.entity_id)
    # The batch's hash and its manufacturer, who sent it.
    batch = session.execute(
        select(MedicineBatch.data_hash, Organisation.msp_id, Role.name.label("role"))
        .join(Medicine, Medicine.id == MedicineBatch.medicine_id)
        .join(Organisation, Organisation.id == Medicine.manufacturer_id)
        .join(Role, Role.id == Organisation.role_id)
        .where(MedicineBatch.id == batch_id)
    ).one()
    session.rollback()  # no transaction while the gateway is asked
    try:
        found = read(gateway, batch, "GetBatch", {"batchId": row.entity_id})
    except LedgerRefused as refused:
        if refused.code != "NOT_FOUND":
            raise
        return "FAILED"
    return "COMMITTED" if found["dataHash"] == batch.data_hash else "MISMATCH"


def check_organisation(session: Session, gateway: GatewayClient, row: Row) -> str:
    """Returns COMMITTED or FAILED. Only the regulator sends these changes."""
    accounts = select(Organisation.msp_id, Role.name.label("role")).join(
        Role, Role.id == Organisation.role_id
    )
    regulator = session.execute(accounts.where(Role.name == "REGULATOR")).one()
    target = session.execute(accounts.where(Organisation.id == uuid.UUID(row.entity_id))).one()
    session.rollback()
    found = read(gateway, regulator, "GetOrganisation", {"mspId": target.msp_id})
    return "COMMITTED" if found["status"] == EXPECTED[row.function_name] else "FAILED"


def reconcile(session: Session, gateway: GatewayClient) -> int:
    rows = old_pending(session)
    session.rollback()
    if not rows:
        print("Nothing to settle.")
    exit_code = 0
    for row in rows:
        what = f"transaction {row.id} ({row.entity_type} {row.entity_id})"
        check = check_batch if row.entity_type == ledger.BATCH else check_organisation
        try:
            outcome = check(session, gateway, row)
        except (LedgerUnavailable, LedgerRefused) as error:
            # Go on: the other organisations may well answer.
            reason = getattr(error, "code", "it could not be reached")
            print(f"{what}: still PENDING, the ledger did not answer: {reason}")
            exit_code = 1
            continue
        if outcome == "MISMATCH":
            print(f"{what}: MISMATCH, the ledger holds another hash. Nothing was changed.")
            exit_code = 1
            continue
        error_code = "NOT_ON_LEDGER" if outcome == "FAILED" else None
        changed = ledger.settle(
            session, row.id, row.entity_type, row.entity_id, outcome, error_code=error_code
        )
        print(f"{what}: {outcome if changed else 'already settled'}")
    return exit_code


def main() -> int:
    security.token_key()  # a missing key stops here, before anything is asked
    with Session(get_engine()) as session:
        return reconcile(session, GatewayClient())


if __name__ == "__main__":
    raise SystemExit(main())
