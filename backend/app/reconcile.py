"""Settles old PENDING transactions by asking the ledger: python -m app.reconcile

A row stays PENDING when nobody learned the outcome of a write. This command looks on the
ledger, which wins any disagreement, and prints what it did, with IDs only. It settles a row only
when the ledger proves the outcome, and ends with 1 if something is left that needs attention.

No user is signed in, so it signs gateway tokens of its own. The API can do this because it holds
the signing key. That is the trust limit of design section 4.1: whoever controls the API could act
as any organisation.
"""

import uuid
from datetime import timedelta

from sqlalchemy import Row, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core import security
from app.core.db import get_engine
from app.models import BlockchainTransaction, Medicine, MedicineBatch, Organisation, Role
from app.services import ledger
from app.services.gateway import GatewayClient, LedgerRefused, LedgerUnavailable

# Younger rows may belong to requests that are still waiting for the gateway (at most 2 minutes).
MIN_AGE = timedelta(minutes=5)
# The status an organisation has after the change was made.
EXPECTED = {"ApproveOrganisation": "APPROVED", "SuspendOrganisation": "SUSPENDED"}


class Unsettled(Exception):
    """The row stays PENDING. The text says why, with no data in it."""


def accounts():
    """Organisations as a token names them."""
    return select(Organisation.msp_id, Role.name.label("role")).join(
        Role, Role.id == Organisation.role_id
    )


def read(gateway: GatewayClient, account: Row, operation: str, args: dict) -> dict:
    token = security.create_gateway_token("service:reconcile", account.msp_id, account.role)
    return gateway.call(account.msp_id, token, operation, args).result


def answer_of(gateway: GatewayClient, account: Row, operation: str, args: dict) -> dict | str:
    """What this gateway's peer holds, or the reason it gave nothing."""
    try:
        return read(gateway, account, operation, args)
    except LedgerRefused as refused:
        return refused.code
    except LedgerUnavailable:
        return "UNREACHABLE"


def check_batch(session: Session, gateway: GatewayClient, row: Row) -> str | None:
    """Returns COMMITTED or FAILED, or None if there is nothing left to settle."""
    batch = session.execute(
        select(MedicineBatch.data_hash, Medicine.manufacturer_id)
        .join(Medicine, Medicine.id == MedicineBatch.medicine_id)
        .where(MedicineBatch.id == uuid.UUID(row.entity_id))
    ).one_or_none()
    if batch is None:
        return None  # the request has recorded a failure and removed it
    maker = session.execute(accounts().where(Organisation.id == batch.manufacturer_id)).one()
    regulator = session.execute(accounts().where(Role.name == "REGULATOR")).one()
    witnesses = session.execute(
        accounts().where(Role.name.in_(("DISTRIBUTOR", "PHARMACY"))).order_by(Role.name)
    ).all()
    session.rollback()  # no transaction while the gateways are asked

    # Both are asked: one peer may be behind, and a batch removed wrongly cannot be brought back.
    args = {"batchId": row.entity_id}
    said_maker = answer_of(gateway, maker, "GetBatch", args)
    said_regulator = answer_of(gateway, regulator, "GetBatch", args)
    # A suspended manufacturer may not read, so the distributor and the pharmacy are asked too.
    others = []
    if said_maker == "ORG_NOT_APPROVED":
        others = [answer_of(gateway, account, "GetBatch", args) for account in witnesses]
    answers = [said_maker, said_regulator, *others]
    found = [said for said in answers if isinstance(said, dict)]
    if any(said["dataHash"] != batch.data_hash for said in found):
        raise Unsettled("MISMATCH, the ledger holds another hash. Nothing was changed.")
    if found:
        return "COMMITTED"
    # Two peers must miss it: the regulator's alone may be behind.
    if said_regulator == "NOT_FOUND" and (said_maker == "NOT_FOUND" or "NOT_FOUND" in others):
        return "FAILED"
    reason = f"the manufacturer's gateway: {said_maker}, the regulator's: {said_regulator}"
    if others:
        reason += f", the distributor's and pharmacy's: {', '.join(others)}"
    raise Unsettled(reason)


def check_organisation(session: Session, gateway: GatewayClient, row: Row) -> str:
    """Returns COMMITTED or FAILED for an approval or a suspension.

    The contract approves only an organisation that is not APPROVED, and suspends only one that
    is. So the two must alternate, and from one change we know the state just before it.
    """
    regulator = session.execute(accounts().where(Role.name == "REGULATOR")).one()
    maker = session.execute(accounts().where(Role.name == "MANUFACTURER")).one()
    target = session.execute(
        accounts().where(Organisation.id == uuid.UUID(row.entity_id))
    ).one_or_none()
    if target is None:
        raise Unsettled("there is no such organisation")
    session.rollback()

    # The ledger first, our records second: any change the ledger already shows has its row by
    # the time the records are read.
    # Two peers are asked, because one may be behind.
    said = [
        answer_of(gateway, account, "GetOrganisation", {"mspId": target.msp_id})
        for account in (regulator, maker)
    ]
    others = session.execute(
        select(
            BlockchainTransaction.function_name,
            BlockchainTransaction.status,
            BlockchainTransaction.created_at,
        )
        .where(
            BlockchainTransaction.entity_type == ledger.ORGANISATION,
            BlockchainTransaction.entity_id == row.entity_id,
            BlockchainTransaction.function_name.in_(EXPECTED),
            BlockchainTransaction.id != row.id,
        )
        .order_by(BlockchainTransaction.created_at)
    ).all()
    if any(other.status == "PENDING" for other in others):
        raise Unsettled("another change for this organisation is pending too")
    committed = [other for other in others if other.status == "COMMITTED"]
    # Requests made close together may have overlapped, and "created_at" is the order of the
    # requests, not of the ledger.
    if any(abs(other.created_at - row.created_at) <= MIN_AGE for other in committed):
        raise Unsettled(
            "another change was made within 5 minutes of it, so their order on the ledger is "
            "not known; an operator must check"
        )
    later = [other for other in committed if other.created_at > row.created_at]
    before = [other for other in committed if other.created_at < row.created_at]

    # The state just after this change: what the next change required, or else today's.
    if later:
        suspended_next = later[0].function_name == "SuspendOrganisation"
        state = "APPROVED" if suspended_next else "not APPROVED"
    else:
        states = [each["status"] if isinstance(each, dict) else each for each in said]
        if not all(isinstance(each, dict) for each in said) or states[0] != states[1]:
            raise Unsettled(
                f"the regulator's gateway: {states[0]}, the manufacturer's: {states[1]}"
            )
        state = states[0]
    wanted = EXPECTED[row.function_name]
    if not (state == wanted or (state == "not APPROVED" and wanted == "SUSPENDED")):
        return "FAILED"
    # The state is right, but it may have been so already. A transaction ID means that the peers
    # endorsed this change, and the opposite change before it means the same. Not so after the
    # same change: both may have been endorsed, and only the earlier one committed.
    previous = before[-1].function_name if before else None
    if previous != row.function_name and (row.tx_id or previous):
        return "COMMITTED"
    raise Unsettled("the records cannot tell whether it happened; an operator must check")


def old_pending(session: Session) -> list[Row]:
    return session.execute(
        select(
            BlockchainTransaction.id,
            BlockchainTransaction.function_name,
            BlockchainTransaction.entity_type,
            BlockchainTransaction.entity_id,
            BlockchainTransaction.tx_id,
            BlockchainTransaction.created_at,
        )
        .where(
            BlockchainTransaction.status == "PENDING",
            BlockchainTransaction.created_at < func.now() - MIN_AGE,
        )
        .order_by(BlockchainTransaction.created_at)
    ).all()


def settle_row(session: Session, gateway: GatewayClient, row: Row) -> str:
    """Returns what was done."""
    if row.function_name == ledger.REGISTER_BATCH:
        outcome = check_batch(session, gateway, row)
    elif row.function_name in EXPECTED:
        outcome = check_organisation(session, gateway, row)
    else:
        raise Unsettled(f"this command does not know {row.function_name}")
    error_code = ledger.NOT_ON_LEDGER if outcome == "FAILED" else None
    if outcome and ledger.settle(
        session, row.id, row.function_name, row.entity_id, outcome, error_code=error_code
    ):
        return outcome
    return "already settled"


def reconcile(session: Session, gateway: GatewayClient) -> int:
    rows = old_pending(session)
    session.rollback()
    if not rows:
        print("Nothing to settle.")
    exit_code = 0
    for row in rows:
        what = f"transaction {row.id} ({row.entity_type} {row.entity_id})"
        # One row that fails must not stop the others.
        try:
            print(f"{what}: {settle_row(session, gateway, row)}")
            continue
        except Unsettled as reason:
            print(f"{what}: still PENDING: {reason}")
        except LedgerUnavailable:
            print(f"{what}: still PENDING: the ledger could not be reached")
        except LedgerRefused as refused:
            print(f"{what}: still PENDING: the ledger answered {refused.code}")
        except SQLAlchemyError as error:
            # A commit may have been applied before the error, so nothing is claimed.
            name = type(error).__name__
            print(f"{what}: outcome not confirmed ({name}); run the command again")
        except Exception as error:
            # The class name only: a message could quote data.
            print(f"{what}: still PENDING: {type(error).__name__}")
        session.rollback()
        exit_code = 1
    return exit_code


def main() -> int:
    security.token_key()  # a missing key stops here, before anything is asked
    with Session(get_engine()) as session:
        return reconcile(session, GatewayClient())


if __name__ == "__main__":
    raise SystemExit(main())
