"""The buyer's check of a label, and the record of every check. What it says is read from the
ledger, never from our copy. The scratch code: services/redemption.py.

A label that cannot be judged is an error, never a result.
"""

import hashlib
import logging
import secrets
import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import get_args

from psycopg.errors import ForeignKeyViolation
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core import codes, labels
from app.core.db import let_go
from app.core.errors import ApiError
from app.models import Medicine, MedicineBatch, Organisation, Role, ScanRecord
from app.schemas.units import UnitStatus
from app.schemas.verify import (
    CheckOut,
    LabelMaker,
    OfflineBundle,
    PackOut,
    RecalledBatch,
    ScanRequest,
)
from app.services import alerts, ledger, recalls, units
from app.services.gateway import GatewayClient, LedgerRefused, LedgerUnavailable
from app.services.users import service_actor

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class LabelCheck:
    """What the label and the ledger say of a pack."""

    result: str
    # None if no manufacturer signed the label. Such a check is not stored.
    unit_code: str | None = None
    # None if we do not know the pack.
    unit_id: uuid.UUID | None = None
    pack: PackOut | None = None
    expired: bool = False
    recall_requested: bool = False
    # The pack's state on the ledger. Never told for a label alone.
    status: str | None = None
    # What the scratch code is compared with. The ledger's hash covers it, so with the results
    # RECALLED and READY it is the right one.
    verifier: bytes | None = field(default=None, repr=False)
    # At the moment when this device used the code. Known only then.
    unusual_activity: bool = False
    checked_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True)
class OnLedger:
    """The answer of VerifyMedicine."""

    batch_id: str
    data_hash: str
    status: str
    expiry_date: date
    recall_status: str


def undecided() -> ApiError:
    return ledger.failure("LEDGER_UNAVAILABLE", "the ledger could not be read; try again later")


def ask(read: ledger.Read, operation: str, args: dict) -> dict | None:
    """The ledger's answer, or None if it has no such record. The buyer learns nothing of any
    other refusal: its text can quote what was sent."""
    try:
        result = read(operation, args)
    except LedgerRefused as refused:
        if refused.code == "NOT_FOUND":
            return None
        log.error("the ledger refused %s: %s", operation, refused.code)
        raise undecided() from None
    except LedgerUnavailable:
        raise undecided() from None
    if not isinstance(result, dict):
        raise unusable(operation)
    return result


def unusable(operation: str) -> ApiError:
    log.error("unusable answer of the ledger to %s", operation)
    return undecided()


def label_key(session: Session, gateway: GatewayClient, msp_id: str) -> str | None:
    """The public key, as PEM, that this manufacturer's labels are checked with, or None."""
    # The ledger takes a key once and never changes it, so one that was found stays right.
    if known := gateway.label_keys.get(msp_id):
        return known
    is_maker = session.scalar(
        select(Organisation.id)
        .join(Role, Role.id == Organisation.role_id)
        .where(Organisation.msp_id == msp_id, Role.name == "MANUFACTURER")
    )
    actor = service_actor(session) if is_maker else None
    session.rollback()  # no transaction while the ledger is read
    if actor is None:
        return None
    organisation = ask(ledger.reader(gateway, actor), "GetOrganisation", {"mspId": msp_id})
    # Empty on the ledger until the manufacturer has recorded one.
    if organisation is None or organisation.get("labelPublicKey") == "":
        return None
    key = organisation.get("labelPublicKey")
    if not labels.usable(key):
        raise unusable("GetOrganisation")
    gateway.label_keys[msp_id] = key
    return key


def on_ledger(read: ledger.Read, unit_code: str) -> OnLedger | None:
    answer = ask(read, "VerifyMedicine", {"unitId": unit_code})
    if answer is None:
        return None
    try:
        found = OnLedger(
            batch_id=answer["batchId"],
            data_hash=answer["dataHash"],
            status=answer["status"],
            expiry_date=date.fromisoformat(answer["expiryDate"]),
            recall_status=answer["recallStatus"],
        )
    except (KeyError, TypeError, ValueError):
        raise unusable("VerifyMedicine") from None
    if (
        not isinstance(found.batch_id, str)
        or not isinstance(found.data_hash, str)
        or found.status not in get_args(UnitStatus)
        or found.recall_status not in ("NONE", "REQUESTED", "RECALLED")
    ):
        raise unusable("VerifyMedicine")
    return found


def says_the_same(
    label: labels.Label, batch: MedicineBatch, medicine: Medicine, manufacturer_msp: str
) -> bool:
    """Whether the label is one that this pack's own manufacturer made for our record."""
    ours = (batch.batch_no, batch.expiry_date.isoformat(), medicine.code, manufacturer_msp)
    printed = (label.batch_no, label.expiry_date, label.medicine_code, label.msp_id)
    # In NFC, as the gateway signs them.
    return all(
        unicodedata.normalize("NFC", mine) == unicodedata.normalize("NFC", theirs)
        for mine, theirs in zip(ours, printed, strict=True)
    )


def check_label(session: Session, gateway: GatewayClient, text: str) -> LabelCheck:
    """Everything that can be said without the scratch code. Ends the session's transaction."""
    label = labels.read(text)
    key = label_key(session, gateway, label.msp_id) if label else None
    if key is None or not labels.signed_by(text, key):
        return LabelCheck("NOT_REGISTERED")

    row = units.find_record(session, label.unit_code)
    if row is None:
        session.rollback()
        return LabelCheck("NOT_REGISTERED", label.unit_code)
    unit, batch, medicine, manufacturer_msp, manufacturer, verifier = row
    # Made before the rows are let go.
    unit_id = unit.id
    expected = units.expected_hashes(row)
    printed_right = says_the_same(label, batch, medicine, manufacturer_msp)
    pack = PackOut(
        brand_name=medicine.brand_name,
        generic_name=medicine.generic_name,
        strength=medicine.strength,
        dosage_form=medicine.dosage_form,
        batch_no=batch.batch_no,
        manufacture_date=batch.manufacture_date,
        expiry_date=batch.expiry_date,
        manufacturer=manufacturer,
    )
    actor = service_actor(session)
    session.rollback()  # no transaction while the ledger is read

    read = ledger.reader(gateway, actor)
    found = on_ledger(read, label.unit_code)
    if found is None:
        # For example a pack whose registration is not settled yet.
        return LabelCheck("NOT_REGISTERED", label.unit_code, unit_id)
    matches = printed_right and units.record_matches(
        read, expected, found.data_hash, found.batch_id
    )
    if matches is None:
        raise undecided()

    if not matches:
        # What our record says may be what was changed, so none of it is shown.
        result, pack = "RECORD_MISMATCH", None
    else:
        result = "RECALLED" if found.recall_status == "RECALLED" else "READY"
    now = datetime.now(UTC)
    return LabelCheck(
        result,
        label.unit_code,
        unit_id,
        pack,
        # The ledger's date, compared as the contract does when a pack is sold.
        expired=now.date() > found.expiry_date,
        recall_requested=found.recall_status == "REQUESTED",
        status=found.status,
        verifier=verifier,
        checked_at=now,
    )


def device_hash(device: str) -> str:
    return hashlib.sha256(f"device:{device}".encode()).hexdigest()


def new_reference() -> str:
    return "".join(secrets.choice(codes.ALPHABET) for _ in range(codes.REFERENCE_LENGTH))


def store(
    session: Session, check: LabelCheck, device: str, *, stage: str, code_result: str, result: str
) -> str | None:
    """Records what the buyer is told and returns its reference. None for a label that nobody
    signed: anyone could otherwise fill the database with invented ones. Raises if the database
    fails: see try_to_store(). Then judges the pack, which never raises."""
    if check.unit_code is None:
        return None
    unit_id = check.unit_id
    while True:
        reference = new_reference()
        try:
            stored = session.scalar(
                insert(ScanRecord)
                .values(
                    unit_id=unit_id,
                    submitted_code=check.unit_code,
                    device_hash=device_hash(device),
                    stage=stage,
                    code_result=code_result,
                    result=result,
                    reference=reference,
                )
                .on_conflict_do_nothing(index_elements=["reference"])
                .returning(ScanRecord.id)
            )
            session.commit()
        except IntegrityError as error:
            session.rollback()
            if unit_id is None or not isinstance(error.orig, ForeignKeyViolation):
                raise
            # The ledger refused the pack's registration, and it was removed since we read it.
            unit_id = None
            continue
        # Nothing is stored if the reference was taken: one of a trillion, so not for long.
        if stored is not None:
            break
    # A pack that the ledger does not have may yet be refused and removed, which an alert would
    # prevent. It is judged once it is there.
    if unit_id is not None and result != "NOT_REGISTERED":
        alerts.after_check(session, unit_id)
    return reference


def try_to_store(
    session: Session, check: LabelCheck, device: str, *, stage: str, code_result: str, result: str
) -> str | None:
    """store() for a result that is known and must reach the buyer: a database that fails now
    costs only the record and its reference."""
    try:
        return store(session, check, device, stage=stage, code_result=code_result, result=result)
    except SQLAlchemyError as error:
        let_go(session, error, "a check was not stored")
        return None


def told(
    check: LabelCheck, result: str, reference: str | None, first_used_at: datetime | None = None
) -> CheckOut:
    return CheckOut(
        result=result,
        pack=check.pack,
        expired=check.expired,
        recall_requested=check.recall_requested,
        reference=reference,
        checked_at=check.checked_at,
        first_used_at=first_used_at,
        # No other result tells of it: somebody who tries out codes could learn from it.
        unusual_activity=result == "PASSED" and check.unusual_activity,
    )


def scan(session: Session, gateway: GatewayClient, asked: ScanRequest) -> CheckOut:
    check = check_label(session, gateway, asked.label)
    reference = try_to_store(
        session, check, asked.device, stage="SCAN", code_result="NONE", result=check.result
    )
    return told(check, check.result, reference)


def offline_bundle(session: Session, gateway: GatewayClient) -> OfflineBundle:
    """The keys of all manufacturers and the recalled batches. A ledger that cannot be read is an
    error: a shorter list would look complete. The contract has no list of recalled batches, so
    that one is from our records."""
    now = datetime.now(UTC)
    makers = session.execute(
        select(Organisation.msp_id, Organisation.name)
        .join(Role, Role.id == Organisation.role_id)
        .where(Role.name == "MANUFACTURER")
    ).all()
    recalled = session.execute(
        select(Organisation.msp_id, Medicine.code, MedicineBatch.batch_no)
        .join(Medicine, Medicine.manufacturer_id == Organisation.id)
        .join(MedicineBatch, MedicineBatch.medicine_id == Medicine.id)
        .where(recalls.in_force(MedicineBatch.id))
    ).all()
    session.rollback()  # no transaction while the ledger is read
    keys = {msp_id: label_key(session, gateway, msp_id) for msp_id, _ in makers}
    return OfflineBundle(
        generated_at=now,
        manufacturers=[
            LabelMaker(msp_id=msp_id, name=name, label_public_key=keys[msp_id])
            for msp_id, name in sorted(map(tuple, makers))
            # Without a key it has signed no label.
            if keys[msp_id] is not None
        ],
        # Sorted here, because the database's order depends on its language.
        recalled_batches=[
            RecalledBatch(msp_id=msp_id, medicine_code=code, batch_no=batch_no)
            for msp_id, code, batch_no in sorted(map(tuple, recalled))
        ],
    )
