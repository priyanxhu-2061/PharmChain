"""Settles old PENDING transactions by asking the ledger: python -m app.reconcile

A row stays PENDING when nobody learned the outcome of a write. This command looks on the
ledger, which wins any disagreement, and prints what it did, with IDs only. It settles a row only
when the ledger proves the outcome, and ends with 1 if something is left that needs attention.

No user is signed in, so it signs gateway tokens of its own. The API can do this because it holds
the signing key. That is the trust limit of design section 4.1: whoever controls the API could act
as any organisation.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import Row, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core import security
from app.core.db import get_engine
from app.core.hashing import recall_reason_hash, shipment_reason_hash
from app.models import (
    BlockchainTransaction,
    MedicineBatch,
    MedicineUnit,
    Organisation,
    Recall,
    Redemption,
    Role,
    Sale,
    Shipment,
)
from app.services import ledger
from app.services.effects import (
    ACCEPT,
    APPROVE_RECALL,
    CANCEL,
    DECIDED,
    RECALL_DECIDED,
    RECORD_SALE,
    REDEEM,
    REGISTER_BATCH,
    REGISTER_UNITS,
    REJECT,
    REJECT_RECALL,
    REQUEST_RECALL,
    TRANSFER,
)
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


@dataclass(frozen=True)
class Evidence:
    """What to ask every gateway about one write, and how to judge each answer.

    An answer is a dict, the record that this gateway's peer holds, or a str, the reason it gave
    none: the code of a refusal, such as "NOT_FOUND", or "UNREACHABLE".
    happened(answer): it shows the change. absent(answer): it shows that there was no change.
    A dict that is neither contradicts our record. A str that is neither says nothing.
    """

    operation: str
    args: dict
    happened: Callable[[dict | str], bool]
    absent: Callable[[dict | str], bool]


def on_ledger_with(data_hash: str, operation: str, args: dict) -> Evidence:
    """For a registration: the ledger holds the record, with this hash, or has never seen it."""
    return Evidence(
        operation,
        args,
        happened=lambda said: isinstance(said, dict) and said["dataHash"] == data_hash,
        absent=lambda said: said == "NOT_FOUND",
    )


def batch_registered(session: Session, row: Row) -> Evidence | None:
    data_hash = session.scalar(
        select(MedicineBatch.data_hash).where(MedicineBatch.id == uuid.UUID(row.entity_id))
    )
    if data_hash is None:
        return None
    return on_ledger_with(data_hash, "GetBatch", {"batchId": row.entity_id})


def units_registered(session: Session, row: Row) -> Evidence | None:
    # One unit is enough: the transaction registers the whole group or nothing.
    unit = session.execute(
        select(MedicineUnit.unit_code, MedicineUnit.data_hash)
        .where(MedicineUnit.group_id == uuid.UUID(row.entity_id))
        .order_by(MedicineUnit.unit_code)
        .limit(1)
    ).one_or_none()
    if unit is None:
        return None
    return on_ledger_with(unit.data_hash, "VerifyMedicine", {"unitId": unit.unit_code})


def shipment_created(session: Session, row: Row) -> Evidence | None:
    found = session.scalar(select(Shipment.id).where(Shipment.id == uuid.UUID(row.entity_id)))
    if found is None:
        return None
    return Evidence(
        "GetShipment",
        {"shipmentId": row.entity_id},
        happened=lambda said: isinstance(said, dict),
        absent=lambda said: said == "NOT_FOUND",
    )


def decision_evidence(
    *,
    operation: str,
    args: dict,
    current: str,
    status: str,
    hash_field: str,
    reason_hash: str | None,
) -> Evidence:
    """For the decision of a shipment or a recall, whose status in our copy is "current".
    "status" is what it has after this decision. NOT_FOUND says nothing: the record is on the
    ledger, so a peer that does not have it is behind."""
    if current != "OPEN":
        # A safeguard: the API records no write about a decided record. Such a write could not
        # be on the ledger, and a peer that shows the record as open contradicts our copy.
        return Evidence(
            operation,
            args,
            happened=lambda said: False,
            absent=lambda said: isinstance(said, dict) and said["status"] != "OPEN",
        )

    def happened(said: dict | str) -> bool:
        return (
            isinstance(said, dict)
            and said["status"] == status
            and (reason_hash is None or said[hash_field] == reason_hash)
        )

    return Evidence(
        operation,
        args,
        happened=happened,
        absent=lambda said: isinstance(said, dict) and not happened(said),
    )


def stored_reason_hash(
    hash_of: Callable[[uuid.UUID, str], str], entity_id: str, reason: str | None
) -> str:
    # Saved with the request. Without it, another's decision could pass for this one.
    if reason is None:
        raise Unsettled("the reason of this decision is not stored; an operator must check")
    return hash_of(uuid.UUID(entity_id), reason)


def shipment_decided(session: Session, row: Row) -> Evidence | None:
    """For an acceptance, rejection or cancellation."""
    shipment = session.execute(
        select(Shipment.status, Shipment.decision_reason).where(
            Shipment.id == uuid.UUID(row.entity_id)
        )
    ).one_or_none()
    if shipment is None:
        return None
    reason_hash = None
    if shipment.status == "OPEN" and row.function_name != ACCEPT:
        reason_hash = stored_reason_hash(
            shipment_reason_hash, row.entity_id, shipment.decision_reason
        )
    return decision_evidence(
        operation="GetShipment",
        args={"shipmentId": row.entity_id},
        current=shipment.status,
        status=DECIDED[row.function_name],
        hash_field="reasonHash",
        reason_hash=reason_hash,
    )


def recall_requested(session: Session, row: Row) -> Evidence | None:
    recall = session.execute(
        select(Recall.batch_id, Recall.reason).where(Recall.id == uuid.UUID(row.entity_id))
    ).one_or_none()
    if recall is None:
        return None
    batch_id = str(recall.batch_id)
    reason_hash = recall_reason_hash(uuid.UUID(row.entity_id), recall.reason)
    # Whatever its status: it may have been decided since.
    return Evidence(
        "GetRecall",
        {"recallId": row.entity_id},
        happened=lambda said: (
            isinstance(said, dict)
            and said["batchId"] == batch_id
            and said["reasonHash"] == reason_hash
        ),
        absent=lambda said: said == "NOT_FOUND",
    )


def recall_decided(session: Session, row: Row) -> Evidence | None:
    """For an approval or a rejection of a recall."""
    recall = session.execute(
        select(Recall.status, Recall.decision_reason).where(Recall.id == uuid.UUID(row.entity_id))
    ).one_or_none()
    if recall is None:
        return None
    reason_hash = None
    if recall.status == "OPEN" and row.function_name == REJECT_RECALL:
        reason_hash = stored_reason_hash(recall_reason_hash, row.entity_id, recall.decision_reason)
    return decision_evidence(
        operation="GetRecall",
        args={"recallId": row.entity_id},
        current=recall.status,
        status=RECALL_DECIDED[row.function_name],
        hash_field="rejectionReasonHash",
        reason_hash=reason_hash,
    )


def only_once(
    table: type, before: str, after: tuple[str, ...], *, by_anyone: bool
) -> Callable[..., Evidence | None]:
    """For a write that a pack can have once, as its sale. "table" holds one row for each pack,
    with the ID of its write. "before" and "after" are the pack's status without it and with it.

    by_anyone: another buyer's device may have made an earlier write that is in doubt. What the
    ledger shows is then credited to nobody. Not so for a sale: only the pharmacy that owns the
    pack can sell it, so the pack is sold by that pharmacy whichever write it was. Left unsettled,
    the pack would stay locked, and its buyer could not check it."""

    def proof(session: Session, row: Row) -> Evidence | None:
        stored = session.scalar(
            select(table.id)
            .join(MedicineUnit, MedicineUnit.id == table.unit_id)
            .where(MedicineUnit.unit_code == row.entity_id)
        )
        if stored is None:
            return None
        # If the row is another write's, that one was made before this was sent, so what the
        # ledger shows is that write and never this one.
        first = stored == row.id
        doubt = by_anyone and ledger.in_doubt(session, row.function_name, row.entity_id) is not None

        def done(said: dict | str) -> bool:
            return isinstance(said, dict) and said["status"] in after

        def not_done(said: dict | str) -> bool:
            return isinstance(said, dict) and said["status"] == before

        def this_one(said: dict | str) -> bool:
            if done(said) and doubt:
                raise Unsettled(
                    "an earlier write that is FAILED here may be the one on the ledger; "
                    "an operator must check"
                )
            return done(said)

        return Evidence(
            "VerifyMedicine",
            {"unitId": row.entity_id},
            happened=this_one if first else lambda said: False,
            absent=not_done if first else done,
        )

    return proof


# For each function (session, row) -> Evidence, or None if its business row is gone: then the
# request has recorded a failure. The evidence must hold plain values, because no database
# transaction is open while the gateways are asked. Approve and suspend: check_organisation.
PROOFS: dict[str, Callable[..., Evidence | None]] = {
    REGISTER_BATCH: batch_registered,
    REGISTER_UNITS: units_registered,
    TRANSFER: shipment_created,
    ACCEPT: shipment_decided,
    REJECT: shipment_decided,
    CANCEL: shipment_decided,
    RECORD_SALE: only_once(Sale, "AT_PHARMACY", ("SOLD", "REDEEMED"), by_anyone=False),
    REDEEM: only_once(Redemption, "SOLD", ("REDEEMED",), by_anyone=True),
    REQUEST_RECALL: recall_requested,
    APPROVE_RECALL: recall_decided,
    REJECT_RECALL: recall_decided,
}


def check_proof(session: Session, gateway: GatewayClient, row: Row) -> str | None:
    """Returns COMMITTED or FAILED, or None if there is nothing left to settle."""
    evidence = PROOFS[row.function_name](session, row)
    if evidence is None:
        return None
    # The manufacturer's first, then in the order of the roles.
    everyone = session.execute(
        accounts().order_by(Role.name != "MANUFACTURER", Role.id, Organisation.msp_id)
    ).all()
    session.rollback()  # no transaction while the gateways are asked

    # All are asked before any answer is judged: one peer may be behind, one may not be allowed
    # to read, and what is removed wrongly cannot be brought back.
    answers = [
        (account, answer_of(gateway, account, evidence.operation, evidence.args))
        for account in everyone
    ]
    happened = [said for _, said in answers if evidence.happened(said)]
    absent = [account.role for account, said in answers if evidence.absent(said)]
    if any(
        isinstance(said, dict) and not evidence.happened(said) and not evidence.absent(said)
        for _, said in answers
    ):
        raise Unsettled("MISMATCH, the ledger holds other data. Nothing was changed.")
    if happened:
        return "COMMITTED"
    # Two peers must agree: the regulator's alone may be behind.
    if "REGULATOR" in absent and len(absent) > 1:
        return "FAILED"
    raise Unsettled(
        "; ".join(
            f"{account.msp_id}: {said if isinstance(said, str) else 'no change'}"
            for account, said in answers
        )
    )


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
            BlockchainTransaction.error_code,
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
    # The ledger holds a change marked for an operator, and nobody knows since when.
    if any(
        other.status == "PENDING" or other.error_code == ledger.OPERATOR_CHECK_NEEDED
        for other in others
    ):
        raise Unsettled("another change for this organisation is not settled either")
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
    if row.function_name in PROOFS:
        outcome = check_proof(session, gateway, row)
    elif row.function_name in EXPECTED:
        outcome = check_organisation(session, gateway, row)
    else:
        raise Unsettled(f"this command does not know {row.function_name}")
    error_code = ledger.NOT_ON_LEDGER if outcome == "FAILED" else None
    if outcome and ledger.settle(
        session, row.id, row.function_name, outcome, error_code=error_code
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
