"""Recalls: the manufacturer of a batch or the regulator asks, the regulator approves or
rejects. The contract decides and enforces. Our copy answers searches, and refuses a request
that the contract would refuse, before it can hold the batch."""

import uuid

from sqlalchemy import String, case, cast, exists, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.hashing import recall_reason_hash
from app.models import BlockchainTransaction, Medicine, MedicineBatch, Organisation, Recall
from app.schemas.recalls import RecallChangeOut, RecallCreate, RecallOut
from app.services import ledger
from app.services.effects import APPROVE_RECALL, RECALL_DECIDED, REJECT_RECALL, REQUEST_RECALL
from app.services.gateway import GatewayClient
from app.services.users import CurrentUser

ACTIONS = {APPROVE_RECALL: "recall.approve", REJECT_RECALL: "recall.reject"}
# Derived from the transactions, so that it can never disagree with them.
UNSETTLED = (
    BlockchainTransaction.entity_id == cast(Recall.id, String),
    BlockchainTransaction.entity_type == ledger.RECALL,
    BlockchainTransaction.status == "PENDING",
)
PENDING = exists().where(*UNSETTLED)
# The request itself is not known to be on the ledger, so it does not count yet.
UNCONFIRMED = exists().where(*UNSETTLED, BlockchainTransaction.function_name == REQUEST_RECALL)


def in_force(batch_id):
    """For a query with a batch ID column: whether our copy holds an approved recall of it.
    APPROVED is saved only once the approval is settled."""
    return exists().where(Recall.batch_id == batch_id, Recall.status == "APPROVED")


# For a query about batches: what the recalls of each one amount to, as the ledger flags it.
BATCH_RECALL_STATUS = case(
    (in_force(MedicineBatch.id), "RECALLED"),
    (
        exists().where(Recall.batch_id == MedicineBatch.id, Recall.status == "OPEN", ~UNCONFIRMED),
        "REQUESTED",
    ),
    else_="NONE",
)


def readable(actor: CurrentUser):
    """The recalls that exist for this user, with what is shown of each."""
    query = (
        select(
            Recall,
            Organisation.msp_id,
            Medicine.code,
            Medicine.brand_name,
            MedicineBatch.batch_no,
            PENDING.label("pending"),
        )
        .join(Organisation, Organisation.id == Recall.requested_by_org)
        .join(MedicineBatch, MedicineBatch.id == Recall.batch_id)
        .join(Medicine, Medicine.id == MedicineBatch.medicine_id)
        # Not the copy this session may already hold.
        .execution_options(populate_existing=True)
    )
    if actor.role == "REGULATOR":
        return query
    if actor.role == "MANUFACTURER":
        return query.where(Medicine.manufacturer_id == actor.organisation_id)
    # Distributors and pharmacies hold packs and must act only on what is in force.
    return query.where(Recall.status == "APPROVED", ~PENDING)


def find(session: Session, actor: CurrentUser, recall_id: uuid.UUID):
    row = session.execute(readable(actor).where(Recall.id == recall_id)).one_or_none()
    # The same answer for no such recall and for one that this user may not see.
    if row is None:
        raise ApiError(404, "NOT_FOUND", "no such recall")
    return row


def shown(
    recall: Recall, requester: str, code: str, brand: str, batch_no: str, pending: bool
) -> RecallOut:
    return RecallOut(
        id=recall.id,
        batch_id=recall.batch_id,
        requested_by=requester,
        status=recall.status,
        pending=pending,
        medicine_code=code,
        brand_name=brand,
        batch_no=batch_no,
        reason=recall.reason,
        decision_reason=recall.decision_reason,
        requested_at=recall.requested_at,
        decided_at=recall.decided_at,
    )


def list_recalls(session: Session, actor: CurrentUser, limit: int, offset: int) -> list[RecallOut]:
    newest_first = readable(actor).order_by(Recall.requested_at.desc(), Recall.id.desc())
    return [shown(*row) for row in session.execute(newest_first.limit(limit).offset(offset))]


def get_recall(session: Session, actor: CurrentUser, recall_id: uuid.UUID) -> RecallOut:
    return shown(*find(session, actor, recall_id))


def answer(
    session: Session,
    actor: CurrentUser,
    key: uuid.UUID,
    outcome: ledger.Outcome,
    saved: list[RecallChangeOut],
) -> tuple[RecallChangeOut, bool]:
    """The answer to a write, and whether that write is unsettled. saved holds the answer as it
    was before the ledger was asked: after a commit on Fabric, a database that has stopped
    answering must not turn it into an error."""
    unsettled = outcome.status == "PENDING"
    if not outcome.replayed:
        changes = {"pending": unsettled, "tx_id": outcome.tx_id}
        return saved[0].model_copy(update=changes), unsettled
    # A repeated request: the recall as it is now.
    try:
        now = get_recall(session, actor, uuid.UUID(outcome.entity_id))
    except ApiError:
        # The reconcile command may have removed it since the row was read.
        ledger.raise_if_failed(ledger.by_key(session, ledger.stored_key(actor, key)))
        raise
    again = RecallChangeOut(
        id=now.id,
        batch_id=now.batch_id,
        requested_by=now.requested_by,
        status=now.status,
        # Of the recall, which another write may be changing by now.
        pending=now.pending,
        tx_id=outcome.tx_id,
    )
    return again, unsettled


def check_no_recall(session: Session, batch_id: uuid.UUID) -> None:
    # The contract allows one open recall of a batch, and none once it is recalled. A request
    # that is not settled yet holds the batch, so it is answered with CHANGE_PENDING instead.
    found = session.scalar(
        select(Recall.id).where(
            Recall.batch_id == batch_id, Recall.status.in_(["OPEN", "APPROVED"]), ~UNCONFIRMED
        )
    )
    if found is not None:
        raise ApiError(409, "INVALID_STATE", "the batch has an open or approved recall")


def request_recall(
    session: Session,
    gateway: GatewayClient,
    actor: CurrentUser,
    key: uuid.UUID,
    new: RecallCreate,
) -> tuple[RecallChangeOut, bool]:
    recall_id = uuid.uuid4()
    saved: list[RecallChangeOut] = []

    def prepare(row_id: uuid.UUID) -> dict:
        maker = session.scalar(
            select(Medicine.manufacturer_id)
            .join(MedicineBatch, MedicineBatch.medicine_id == Medicine.id)
            .where(MedicineBatch.id == new.batch_id)
        )
        # The same answer for no such batch and for another manufacturer's.
        if maker is None or (actor.role == "MANUFACTURER" and maker != actor.organisation_id):
            raise ApiError(404, "NOT_FOUND", "no such batch")
        check_no_recall(session, new.batch_id)
        ledger.take(session, MedicineBatch, [new.batch_id], row_id)
        # Again: another request may have settled while we waited for the batch.
        check_no_recall(session, new.batch_id)
        session.add(
            Recall(
                id=recall_id,
                batch_id=new.batch_id,
                requested_by_org=actor.organisation_id,
                requested_by=actor.id,
                reason=new.reason,
                status="OPEN",
            )
        )
        session.flush()
        saved.append(
            RecallChangeOut(
                id=recall_id,
                batch_id=new.batch_id,
                requested_by=actor.msp_id,
                status="OPEN",
                pending=True,
                tx_id=None,
            )
        )
        return {
            "recallId": str(recall_id),
            "batchId": str(new.batch_id),
            "reasonHash": recall_reason_hash(recall_id, new.reason),
        }

    outcome = ledger.submit(
        session,
        gateway,
        actor,
        key=key,
        operation=REQUEST_RECALL,
        request=new.model_dump(mode="json"),
        entity_type=ledger.RECALL,
        entity_id=str(recall_id),
        action="recall.request",
        prepare=prepare,
    )
    return answer(session, actor, key, outcome, saved)


def decide(
    session: Session,
    gateway: GatewayClient,
    actor: CurrentUser,
    key: uuid.UUID,
    recall_id: uuid.UUID,
    operation: str,
    reason: str | None = None,
) -> tuple[RecallChangeOut, bool]:
    """Approve or reject."""
    saved: list[RecallChangeOut] = []

    def prepare(row_id: uuid.UUID) -> dict:
        recall = find(session, actor, recall_id)[0]
        if actor.role != "REGULATOR":
            raise ApiError(403, "FORBIDDEN", "only the regulator decides a recall")
        ledger.check_open(recall.status, "recall")
        ledger.take(session, MedicineBatch, [recall.batch_id], row_id)
        # Read again: it may have been decided while we waited for the batch.
        recall, requester, *_ = find(session, actor, recall_id)
        ledger.check_open(recall.status, "recall")
        args = {"recallId": str(recall_id)}
        if reason is not None:
            recall.decision_reason = reason
            args["reasonHash"] = recall_reason_hash(recall_id, reason)
        saved.append(
            RecallChangeOut(
                id=recall_id,
                batch_id=recall.batch_id,
                requested_by=requester,
                status="OPEN",
                pending=True,
                tx_id=None,
            )
        )
        return args

    outcome = ledger.submit(
        session,
        gateway,
        actor,
        key=key,
        operation=operation,
        request={"recallId": str(recall_id), "reason": reason},
        entity_type=ledger.RECALL,
        entity_id=str(recall_id),
        action=ACTIONS[operation],
        prepare=prepare,
    )
    result, unsettled = answer(session, actor, key, outcome, saved)
    if not outcome.replayed and not unsettled:
        result = result.model_copy(update={"status": RECALL_DECIDED[operation]})
    return result, unsettled
