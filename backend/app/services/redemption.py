"""The one use of a pack's scratch code. The contract decides whether it is the first.

An unknown outcome is told as WAITING, never as a pass or as a copy.
"""

import hmac
import logging
import uuid
from dataclasses import replace
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core import codes
from app.core.db import end, let_go
from app.core.errors import ApiError
from app.models import (
    BlockchainTransaction,
    MedicineUnit,
    PepperVersion,
    Redemption,
    Sale,
    ScanRecord,
)
from app.schemas.verify import CheckOut, RedeemRequest
from app.services import alerts, ledger, units
from app.services.effects import REDEEM
from app.services.gateway import GatewayClient
from app.services.users import CurrentUser, service_actor
from app.services.verification import (
    LabelCheck,
    check_label,
    device_hash,
    on_ledger,
    store,
    told,
    try_to_store,
    undecided,
)

log = logging.getLogger(__name__)

# So many wrong codes for one pack within this time stop further ones.
MOST_WRONG = 10
WRONG_WITHIN = timedelta(hours=1)
# Part of every key stored for a buyer, so that none is equal to a key that a user sent.
BUYERS_KEYS = uuid.UUID("6b1c6f0e-3f0b-4d53-9a39-5f0c1f6f2f7d")


def redeem(
    session: Session, gateway: GatewayClient, key: uuid.UUID, asked: RedeemRequest
) -> CheckOut:
    if not codes.well_formed(asked.code):
        # A slip of the hand, not an attempt: nothing is compared and nothing is counted.
        raise ApiError(422, "INVALID_INPUT", "a scratch code has 10 letters and digits")
    check = check_label(session, gateway, asked.label)
    result, code_result, used_at = check.result, "NONE", None
    if check.result == "READY":
        pepper = only_pepper(session)
        if too_many_wrong(session, check):
            result = "TRY_LATER"
        elif not hmac.compare_digest(
            codes.verifier(pepper, check.unit_code, asked.code), check.verifier
        ):
            return wrong_code(session, check, asked.device)
        else:
            code_result = "RIGHT"
            check, result, used_at = use_code(session, gateway, check, asked.device, key)
    # The ledger may have taken the code by now, so nothing below may turn this into an error.
    reference = try_to_store(
        session, check, asked.device, stage="REDEEM", code_result=code_result, result=result
    )
    return told(check, result, reference, used_at)


def only_pepper(session: Session) -> bytes:
    """The pepper that every verifier was made with. Another one is our own fault: with it, the
    right code would look wrong."""
    pepper = units.checked_pepper(session)
    # Each verifier names a version that is in this table, and this database role may not read
    # which one. So a second version must stop every check here until it is dealt with.
    if session.scalar(
        select(PepperVersion.version).where(PepperVersion.version != codes.KEY_VERSION).limit(1)
    ):
        log.error("there is more than one version of the pepper")
        raise ApiError(
            500, "WRONG_PEPPER", "there is more than one version of the pepper; no code is checked"
        )
    return pepper


def too_many_wrong(session: Session, check: LabelCheck) -> bool:
    # By the database's clock, which also set scanned_at.
    count = session.scalar(
        select(func.count())
        .select_from(ScanRecord)
        .where(
            ScanRecord.unit_id == check.unit_id,
            ScanRecord.code_result == "WRONG",
            ScanRecord.scanned_at > func.now() - WRONG_WITHIN,
        )
    )
    return count >= MOST_WRONG


def wrong_code(session: Session, check: LabelCheck, device: str) -> CheckOut:
    """Told only once it is counted. Otherwise the limit would end when the database is full."""
    try:
        reference = store(
            session, check, device, stage="REDEEM", code_result="WRONG", result="WRONG_CODE"
        )
    except SQLAlchemyError as error:
        let_go(session, error, "a check was not stored")
        raise ApiError(503, "DATABASE_UNAVAILABLE", "the database does not answer") from None
    return told(check, "WRONG_CODE", reference)


class CodeUsed(Exception):
    """The code was used since our records were read."""


# What is told of a right code: the check, as last read from the ledger, the result, and when the
# code was first used.
Verdict = tuple[LabelCheck, str, datetime | None]


def use_code(
    session: Session, gateway: GatewayClient, check: LabelCheck, device: str, key: uuid.UUID
) -> Verdict:
    """Uses the right code, once, and says what the buyer is told."""
    device_id = device_hash(device)
    # Neither the code nor the device can be found out from it.
    own_key = uuid.uuid5(BUYERS_KEYS, f"{device_id}:{key}")
    actor = service_actor(session)
    if verdict := from_records(session, actor, check, device_id, own_key):
        return verdict

    refused = None
    try:
        outcome, unusual = send(session, gateway, actor, check, device_id, own_key)
        if outcome.status != "COMMITTED":
            return check, "WAITING", None
        if outcome.replayed:
            # The first request with this key ended after our records were read.
            return passed_before(session, check, device_id)
        return replace(check, unusual_activity=unusual), "PASSED", None
    except CodeUsed:
        session.rollback()  # with it goes what submit() had begun
    except ApiError as error:
        session.rollback()
        if error.code == "CHANGE_PENDING":
            return check, "WAITING", None
        if error.code not in (
            "ALREADY_REDEEMED", "NOT_SOLD", "RECALLED", "CONFLICT", ledger.OPERATOR_CHECK_NEEDED,
        ):  # fmt: skip
            raise
        refused = error
        if error.code != ledger.OPERATOR_CHECK_NEEDED:
            record_refusal(session, actor, own_key, error.code)
        # The pack is not as it was when it was read.
        check = read_again(gateway, actor, check)
        if check.result == "RECALLED":
            return check, "RECALLED", None

    if verdict := from_records(session, actor, check, device_id, own_key):
        return verdict
    # The peer that is read still shows the pack as sold and unused. After these two a second try
    # can pass, but only with another key: this one repeats the refusal for ever.
    if refused and refused.code in ("CONFLICT", "NOT_SOLD"):
        raise refused
    # Otherwise that peer is behind, and will show the use or the recall soon.
    return check, "WAITING", None


def record_refusal(session: Session, actor: CurrentUser, own_key: uuid.UUID, code: str) -> None:
    """Makes sure that the refused use is FAILED, because submit() only logs it if it could not
    record that. Left PENDING, it would look like this device's own use of a pack that somebody
    else had used. No result is given on such a record."""
    try:
        row = ledger.by_key(session, ledger.stored_key(actor, own_key))
        if row.status == "PENDING":
            ledger.settle(session, row.id, REDEEM, "FAILED", error_code=code)
            row = ledger.by_key(session, ledger.stored_key(actor, own_key))
        recorded = row.status == "FAILED"
        session.rollback()  # no transaction while the ledger is read
    except Exception as fault:
        # The class name only: a message could quote data.
        log.error("a refused use was not recorded: %s", type(fault).__name__)
        session.invalidate()  # the connection may be gone, and then a rollback fails too
        recorded = False
    if not recorded:
        raise ApiError(503, "DATABASE_UNAVAILABLE", "the outcome could not be recorded")


def read_again(gateway: GatewayClient, actor: CurrentUser, check: LabelCheck) -> LabelCheck:
    found = on_ledger(ledger.reader(gateway, actor), check.unit_code)
    if found is None:
        raise undecided()
    return replace(
        check,
        result="RECALLED" if found.recall_status == "RECALLED" else check.result,
        recall_requested=found.recall_status == "REQUESTED",
        status=found.status,
    )


def from_records(
    session: Session, actor: CurrentUser, check: LabelCheck, device_id: str, own_key: uuid.UUID
) -> Verdict | None:
    """What the state on the ledger means for this device, or None if the use can be sent.
    Our records are read after the ledger: whatever it shows of our own writes has its row by
    then. Ends the transaction."""
    use = session.execute(
        select(
            Redemption.device_hash,
            Redemption.redeemed_at,
            BlockchainTransaction.status,
            BlockchainTransaction.idempotency_key,
        )
        .outerjoin(BlockchainTransaction, BlockchainTransaction.id == Redemption.id)
        .where(Redemption.unit_id == check.unit_id)
    ).one_or_none()
    sale = session.scalar(select(Sale.id).where(Sale.unit_id == check.unit_id))
    doubt = ledger.in_doubt(session, REDEEM, check.unit_code)
    session.rollback()

    # The peer that was asked can be behind. A use that is settled here counts all the same.
    settled = use is not None and use.status == "COMMITTED"
    if check.status == "REDEEMED" or settled:
        if doubt and not settled:
            # The use on the ledger may be this one, and nobody knows from which device. An honest
            # buyer must not hear of a copy because of our own fault.
            log.error(
                "transaction %s is FAILED here, but its pack is used on the ledger; "
                "an operator must check",
                doubt,
            )
            return check, "WAITING", None
        if use is None:
            return check, "ALREADY_USED", None
        if use.device_hash != device_id:
            return check, "ALREADY_USED", use.redeemed_at
        if use.idempotency_key == ledger.stored_key(actor, own_key):
            return passed_before(session, check, device_id)
        return check, "ALREADY_CHECKED", use.redeemed_at
    if check.status != "SOLD":
        # A sale that we know of is not denied because the peer does not show it yet.
        return check, "WAITING" if sale else "NO_SALE", None
    # Whether an earlier change is unsettled is for ledger.take() to say, which locks the pack.
    return None


def passed_before(session: Session, check: LabelCheck, device_id: str) -> Verdict:
    """The pass once more, for the request that used the code. Ends the transaction."""
    unusual = alerts.unusual_activity(session, check.unit_id, device_id)
    end(session)
    return replace(check, unusual_activity=unusual), "PASSED", None


def send(
    session: Session,
    gateway: GatewayClient,
    actor: CurrentUser,
    check: LabelCheck,
    device_id: str,
    own_key: uuid.UUID,
) -> tuple[ledger.Outcome, bool]:
    """The outcome, and whether this first use is told of unusual activity."""
    unusual = False

    def prepare(row_id: uuid.UUID) -> dict:
        ledger.take(session, MedicineUnit, [check.unit_id], row_id)
        added = session.scalar(
            insert(Redemption)
            .values(id=row_id, unit_id=check.unit_id, device_hash=device_id)
            .on_conflict_do_nothing(index_elements=["unit_id"])
            .returning(Redemption.id)
        )
        if added is None:
            raise CodeUsed
        # Before the ledger is asked: whatever goes wrong here uses nothing up.
        nonlocal unusual
        unusual = alerts.unusual_activity(session, check.unit_id, device_id)
        return {"unitId": check.unit_code}

    outcome = ledger.submit(
        session,
        gateway,
        actor,
        key=own_key,
        operation=REDEEM,
        # Its hash is stored. A scratch code in it could be found by trying them all.
        request={"unitCode": check.unit_code},
        entity_type=ledger.UNIT,
        entity_id=check.unit_code,
        action="unit.redeem",
        prepare=prepare,
    )
    return outcome, unusual
