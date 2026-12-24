"""One row in blockchain_transactions for each write sent to the ledger.

The row is saved as PENDING before the gateway is called, and changed only when the outcome is
known. So a crash or a lost answer leaves a PENDING row for app/reconcile.py, never a false one.
"""

import hashlib
import json
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core import security
from app.core.errors import ApiError
from app.models import AuditLog, BlockchainTransaction, MedicineBatch
from app.services.gateway import CommitUnknown, GatewayClient, LedgerRefused, LedgerUnavailable
from app.services.users import CurrentUser

log = logging.getLogger(__name__)

BATCH = "medicine_batch"
ORGANISATION = "organisation"
# The one operation whose business row goes when it fails.
REGISTER_BATCH = "RegisterMedicineBatch"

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
    # The reconcile command's finding, not a refusal the request itself met.
    NOT_ON_LEDGER: "the ledger did not hold this transaction when checked",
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


@dataclass(frozen=True)
class Outcome:
    entity_id: str
    status: str  # COMMITTED or PENDING; a failure is raised instead
    tx_id: str | None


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
        message = MESSAGES.get(row.error_code, FAILED_MESSAGE)
        # Sending it again is for the operator to decide, so no retry is suggested.
        if row.error_code != OPERATOR_CHECK_NEEDED:
            message += NEW_KEY
        raise failure(row.error_code, message)


def recorded(row: BlockchainTransaction, request_hash: str) -> Outcome:
    """What a repeated request is told."""
    if row.request_hash != request_hash:
        raise ApiError(
            409, "IDEMPOTENCY_MISMATCH", "this Idempotency-Key was used for another request"
        )
    raise_if_failed(row)
    return Outcome(row.entity_id, row.status, row.tx_id)


def settle(
    session: Session,
    row_id: uuid.UUID,
    function_name: str,
    entity_id: str,
    status: str,
    tx_id: str | None = None,
    error_code: str | None = None,
) -> bool:
    """Records an outcome and commits. False if the row was not PENDING any more: the request
    and the reconcile command must not overwrite each other."""
    values = {"status": status, "error_code": error_code}
    if tx_id:
        values["tx_id"] = tx_id
    changed = session.scalar(
        update(BlockchainTransaction)
        .where(BlockchainTransaction.id == row_id, BlockchainTransaction.status == "PENDING")
        .values(**values)
        .returning(BlockchainTransaction.id)
    )
    # A batch that is not on the ledger goes, so that its number can be used again. In the same
    # database transaction: never a FAILED row with its batch still there.
    if changed and status == "FAILED" and function_name == REGISTER_BATCH:
        session.execute(delete(MedicineBatch).where(MedicineBatch.id == uuid.UUID(entity_id)))
    session.commit()
    return changed is not None


def mark_for_operator(session: Session, row_id: uuid.UUID, tx_id: str) -> None:
    """The one correction of a settled row, so that a repeated request is warned too."""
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
    prepare: Callable[[], dict],
) -> Outcome:
    """Sends one write to the ledger, once for each key.

    prepare() adds the business row to the session, if there is one, and returns the arguments
    of the contract function. It runs only for a new key.
    """
    own_key = stored_key(actor, key)
    text = json.dumps([operation, request], sort_keys=True, separators=(",", ":"))
    request_hash = hashlib.sha256(text.encode()).hexdigest()

    row = by_key(session, own_key)
    if row is not None:
        return recorded(row, request_hash)
    # Another request may have saved the key since. Then this waits for it and inserts nothing.
    row_id = session.scalar(
        insert(BlockchainTransaction)
        .values(
            function_name=operation,
            entity_type=entity_type,
            entity_id=entity_id,
            idempotency_key=own_key,
            request_hash=request_hash,
            status="PENDING",
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
        .returning(BlockchainTransaction.id)
    )
    if row_id is None:
        return recorded(by_key(session, own_key), request_hash)
    args = prepare()
    session.add(
        AuditLog(user_id=actor.id, action=action, entity_type=entity_type, entity_id=entity_id)
    )
    # Saved before the call. From here to the answer there is no transaction and no connection.
    session.commit()

    status, tx_id, error = "PENDING", None, None
    try:
        token = security.create_gateway_token(str(actor.id), actor.msp_id, actor.role)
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

    try:
        changed = settle(
            session, row_id, operation, entity_id, status, tx_id, error.code if error else None
        )
        if not changed:
            # The reconcile command got there first.
            row = by_key(session, own_key)
            if status == "COMMITTED" and row.status == "FAILED":
                # Our record is wrong: the caller must not hear that nothing was written.
                log.error("transaction %s is on the ledger (%s) but FAILED here", row_id, tx_id)
                try:
                    mark_for_operator(session, row_id, tx_id)
                except SQLAlchemyError as fault:
                    # The caller must be warned all the same.
                    log.error("transaction %s not marked: %s", row_id, type(fault).__name__)
                    session.rollback()
                raise failure(OPERATOR_CHECK_NEEDED, MESSAGES[OPERATOR_CHECK_NEEDED])
            return recorded(row, request_hash)
    except SQLAlchemyError as fault:
        # The row stays PENDING for the reconcile command. After a commit on Fabric the caller
        # must not hear of a failure, so the answer is "pending".
        log.error("outcome of transaction %s not recorded: %s", row_id, type(fault).__name__)
        session.rollback()
        if status == "COMMITTED":
            status = "PENDING"
    if error:
        raise error
    return Outcome(entity_id, status, tx_id)
