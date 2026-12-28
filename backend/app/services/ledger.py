"""One row in blockchain_transactions for each write sent to the ledger.

The row is saved as PENDING before the gateway is called, and changed only when the outcome is
known. So a crash or a lost answer leaves a PENDING row for app/reconcile.py, never a false one.
"""

import hashlib
import json
import logging
import traceback
import uuid
from collections.abc import Callable, Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import security
from app.core.errors import ApiError
from app.models import AuditLog, BlockchainTransaction, MedicineBatch, MedicineUnit
from app.services.effects import EFFECTS
from app.services.gateway import CommitUnknown, GatewayClient, LedgerRefused, LedgerUnavailable
from app.services.users import CurrentUser

log = logging.getLogger(__name__)
BACKEND = str(Path(__file__).parents[2])

BATCH = "medicine_batch"
ORGANISATION = "organisation"
UNIT_GROUP = "unit_group"
SHIPMENT = "shipment"
# One pack. Its entity ID is the unit code, which a request names before anything is read.
UNIT = "medicine_unit"
RECALL = "recall"
# Every table with a pending_tx_id. settle() releases the rows of a transaction in all of them.
LOCKED = (MedicineBatch, MedicineUnit)

# The HTTP status of a failed write, worked out from its code alone, so that a repeated request
# gets the same one as the first. The first four lines follow gateway/src/fabric.ts.
STATUS = {
    "UNAUTHORISED": 403, "ORG_NOT_APPROVED": 403, "NOT_OWNER": 403, "ROLE_NOT_ALLOWED": 403,
    "NOT_FOUND": 404,
    "INVALID_INPUT": 400, "INVALID_EXPIRY": 400, "GROUP_TOO_LARGE": 400,
    "LEDGER_UNAVAILABLE": 503,
    "GATEWAY_ERROR": 502,
    "OPERATOR_CHECK_NEEDED": 500,
}  # fmt: skip
# Set by the reconcile command on a row that the ledger does not hold.
NOT_ON_LEDGER = "NOT_ON_LEDGER"
# Fabric committed a transaction that our row, already FAILED, says did not happen.
OPERATOR_CHECK_NEEDED = "OPERATOR_CHECK_NEEDED"
MESSAGES = {
    # The reconcile command's finding, not a refusal the request itself met. The ledger may hold
    # it by now, and recording that may have failed (see submit), so no retry is suggested.
    NOT_ON_LEDGER: "the ledger did not hold this transaction when checked; "
    "ask an operator before sending it again",
    OPERATOR_CHECK_NEEDED: "the ledger holds this transaction but our record says it failed; "
    "an operator must check",
}
UNAVAILABLE_MESSAGE = "the ledger could not process the request; nothing was written"
# A failure is recorded under its key and repeated for every later request with that key.
NEW_KEY = "; to try again, use a new Idempotency-Key"


FAILED_MESSAGE = "this request failed; nothing was written"


def failure(code: str, message: str = FAILED_MESSAGE) -> ApiError:
    # Every other code is a conflict.
    return ApiError(STATUS.get(code, 409), code, message)


# Asks for one operation that only reads, with its arguments.
Read = Callable[[str, dict], Any]


def reader(gateway: GatewayClient, actor: CurrentUser) -> Read:
    """Reads the ledger for this user, for a few calls right away: the token is short-lived."""
    token = security.create_gateway_token(actor.subject, actor.msp_id, actor.role)
    return lambda operation, args: gateway.call(actor.msp_id, token, operation, args).result


@dataclass(frozen=True)
class Outcome:
    entity_id: str
    status: str  # COMMITTED or PENDING; a failure is raised instead
    tx_id: str | None
    # An earlier request with this key was first: this one saved nothing and sent nothing.
    replayed: bool = False


def by_key(session: Session, own_key: uuid.UUID) -> BlockchainTransaction | None:
    return session.scalar(
        select(BlockchainTransaction)
        .where(BlockchainTransaction.idempotency_key == own_key)
        # Not the copy this session may already hold.
        .execution_options(populate_existing=True)
    )


def stored_key(actor: CurrentUser, key: uuid.UUID) -> uuid.UUID:
    # A key is stored together with its organisation, so two organisations that send the same
    # key have nothing to do with each other.
    return uuid.uuid5(actor.organisation_id, str(key))


def raise_if_failed(row: BlockchainTransaction) -> None:
    if row.status == "FAILED":
        # For the codes in MESSAGES, sending it again is for an operator to decide.
        raise failure(row.error_code, MESSAGES.get(row.error_code, FAILED_MESSAGE + NEW_KEY))


def in_doubt(session: Session, function_name: str, entity_id: str) -> uuid.UUID | None:
    """A write of this kind that is FAILED here although the ledger may hold it, or does."""
    return session.scalar(
        select(BlockchainTransaction.id)
        .where(
            BlockchainTransaction.entity_id == entity_id,
            BlockchainTransaction.function_name == function_name,
            BlockchainTransaction.status == "FAILED",
            BlockchainTransaction.error_code.in_((NOT_ON_LEDGER, OPERATOR_CHECK_NEEDED)),
        )
        .limit(1)
    )


def hash_of(operation: str, request: dict) -> str:
    text = json.dumps([operation, request], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def known(
    session: Session, actor: CurrentUser, *, key: uuid.UUID, operation: str, request: dict
) -> Outcome | None:
    """What a repeated request is told, or None for a new key. Sends nothing. Raises, as submit()
    does, if the first request failed or was another one."""
    row = by_key(session, stored_key(actor, key))
    if row is None:
        return None
    if row.request_hash != hash_of(operation, request):
        raise ApiError(
            409, "IDEMPOTENCY_MISMATCH", "this Idempotency-Key was used for another request"
        )
    raise_if_failed(row)
    return Outcome(row.entity_id, row.status, row.tx_id, replayed=True)


def take(session: Session, table: type, ids: Collection[uuid.UUID], row_id: uuid.UUID) -> None:
    """Locks these rows for one ledger write until settle() releases them. For use in prepare():
    a refusal there undoes the whole request, so its key stays free. "table" is one of LOCKED.

    Call it once for each table, with all its IDs, and in the order of LOCKED. Otherwise two
    requests can wait for each other, and PostgreSQL ends one of them with an error.
    """
    # Waits for a request that is taking the same rows, then sees that they are gone. In ID
    # order, so that two requests never wait for each other. key_share: a new row that only
    # refers to one of these need not wait.
    free = session.scalars(
        select(table.id)
        .where(table.id.in_(ids), table.pending_tx_id.is_(None))
        .order_by(table.id)
        .with_for_update(key_share=True)
    ).all()
    if len(free) != len(set(ids)):
        raise ApiError(
            409, "CHANGE_PENDING", "an earlier change is not settled yet; try again later"
        )
    session.execute(update(table).where(table.id.in_(free)).values(pending_tx_id=row_id))


def check_open(status: str, what: str) -> None:
    # The contract answers a shipment or a recall once. A request that it would refuse must not
    # hold rows that may have moved on since.
    if status != "OPEN":
        raise ApiError(409, "INVALID_STATE", f"the {what} is already decided")


def settle(
    session: Session,
    row_id: uuid.UUID,
    function_name: str,
    status: str,
    tx_id: str | None = None,
    error_code: str | None = None,
) -> bool:
    """Records an outcome with its effect, releases what the write had locked, and commits. False
    if the row was not PENDING any more: the request and the reconcile command must not
    overwrite each other. With the status PENDING only a transaction ID is recorded."""
    values = {"status": status, "error_code": error_code}
    if tx_id:
        values["tx_id"] = tx_id
    row = session.scalar(
        update(BlockchainTransaction)
        .where(BlockchainTransaction.id == row_id, BlockchainTransaction.status == "PENDING")
        .values(**values)
        .returning(BlockchainTransaction),
        execution_options={"populate_existing": True},
    )
    if row is not None and status != "PENDING":
        for table in LOCKED:
            # In ID order, as in take(), before anything changes them.
            session.execute(
                select(table.id)
                .where(table.pending_tx_id == row_id)
                .order_by(table.id)
                .with_for_update(key_share=True)
            )
        # A function that is not listed stops here, and its row stays PENDING.
        effect = EFFECTS[function_name]
        (effect.on_committed if status == "COMMITTED" else effect.on_failed)(session, row)
        for table in LOCKED:
            session.execute(
                update(table).where(table.pending_tx_id == row_id).values(pending_tx_id=None)
            )
    session.commit()
    return row is not None


def place_of(fault: Exception, operation: str) -> str:
    """For the log: what failed and the last line of our own code it passed. Never its message,
    which could quote data."""
    last = [
        each
        for each in traceback.extract_tb(fault.__traceback__)
        if each.filename.startswith(BACKEND) and "site-packages" not in each.filename
    ][-1]
    return f"{type(fault).__name__} in {operation} at {last.filename}:{last.lineno}"


def mark_for_operator(session: Session, row_id: uuid.UUID, tx_id: str) -> None:
    """The one correction of a settled row, so that a repeated request is warned too. The effect
    of a failure has run and its rows are released; that is not undone here, because they may
    have changed since."""
    session.execute(
        update(BlockchainTransaction)
        .where(
            BlockchainTransaction.id == row_id,
            BlockchainTransaction.status == "FAILED",
            BlockchainTransaction.error_code == NOT_ON_LEDGER,
        )
        .values(error_code=OPERATOR_CHECK_NEEDED, tx_id=tx_id)
    )
    session.commit()


def submit(
    session: Session,
    gateway: GatewayClient,
    actor: CurrentUser,
    *,
    key: uuid.UUID,
    operation: str,
    request: dict,
    entity_type: str,
    entity_id: str,
    action: str,
    prepare: Callable[[uuid.UUID], dict],
) -> Outcome:
    """Sends one write to the ledger, once for each key.

    prepare() gets the ID of the row in blockchain_transactions. It adds the business rows to the
    session, takes what the write changes, and returns the arguments of the contract function.
    It runs only for a new key.
    """
    if operation not in EFFECTS:
        raise LookupError(f"{operation} has no entry in EFFECTS")

    def repeated() -> Outcome | None:
        return known(session, actor, key=key, operation=operation, request=request)

    if outcome := repeated():
        return outcome
    own_key = stored_key(actor, key)
    # Another request may have saved the key since. Then this waits for it and inserts nothing.
    row_id = session.scalar(
        insert(BlockchainTransaction)
        .values(
            function_name=operation,
            entity_type=entity_type,
            entity_id=entity_id,
            idempotency_key=own_key,
            request_hash=hash_of(operation, request),
            status="PENDING",
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
        .returning(BlockchainTransaction.id)
    )
    if row_id is None:
        return repeated()
    args = prepare(row_id)
    session.add(
        AuditLog(user_id=actor.id, action=action, entity_type=entity_type, entity_id=entity_id)
    )
    # Saved before the call. From here to the answer there is no transaction and no connection.
    session.commit()

    status, tx_id, error = "PENDING", None, None
    try:
        token = security.create_gateway_token(actor.subject, actor.msp_id, actor.role)
        tx_id = gateway.call(actor.msp_id, token, operation, args).tx_id
        status = "COMMITTED"
    except CommitUnknown as unknown:
        tx_id = unknown.tx_id
    except LedgerRefused as refused:
        # A conflict may pass on a second try; any other refusal needs a change first.
        message = refused.message + (NEW_KEY if refused.code == "CONFLICT" else "")
        status, tx_id, error = "FAILED", refused.tx_id, failure(refused.code, message)
    except LedgerUnavailable:
        status, error = "FAILED", failure("LEDGER_UNAVAILABLE", UNAVAILABLE_MESSAGE + NEW_KEY)

    # Nothing that fails in here may reach the caller, not even an ApiError of an effect: after a
    # commit on Fabric the caller must not hear of a failure.
    earlier = None
    try:
        if not settle(session, row_id, operation, status, tx_id, error.code if error else None):
            # The reconcile command got there first.
            earlier = by_key(session, own_key)
    except Exception as fault:
        # A lost database, or a bug in an effect. The row stays PENDING for the reconcile
        # command, and a write that Fabric committed is answered as "pending".
        session.rollback()
        if status == "COMMITTED":
            status = "PENDING"
        # Last, and not trusted either.
        try:
            place = place_of(fault, operation)
        except Exception:
            place = type(fault).__name__
        log.error("outcome of transaction %s not recorded: %s", row_id, place)

    if earlier is not None:
        if status == "COMMITTED" and earlier.status == "FAILED":
            # Our record is wrong: the caller must not hear that nothing was written.
            log.error("transaction %s is on the ledger (%s) but FAILED here", row_id, tx_id)
            try:
                mark_for_operator(session, row_id, tx_id)
            except Exception as fault:
                # The caller must be warned all the same.
                log.error("transaction %s not marked: %s", row_id, type(fault).__name__)
                session.rollback()
            raise failure(OPERATOR_CHECK_NEEDED, MESSAGES[OPERATOR_CHECK_NEEDED])
        raise_if_failed(earlier)
        return Outcome(earlier.entity_id, earlier.status, earlier.tx_id)
    if error:
        raise error
    return Outcome(entity_id, status, tx_id)
