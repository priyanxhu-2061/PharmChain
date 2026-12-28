"""The regulator examines a pack, opens a case and closes it with a decision. All of it is in our
database only: the ledger is not asked, and does not protect it."""

import uuid
from string import ascii_uppercase

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, aliased

from app.core.errors import ApiError
from app.models import (
    AuditLog,
    BlockchainTransaction,
    Investigation,
    Medicine,
    MedicineBatch,
    MedicineUnit,
    Organisation,
    Redemption,
    Sale,
    ScanRecord,
    SuspiciousActivity,
    User,
)
from app.schemas.review import (
    AlertOut,
    CaseClose,
    CaseOut,
    ExaminedPackOut,
    PackCheckOut,
    PackSaleOut,
)
from app.services import alerts
from app.services.users import CurrentUser

SHOWN_CHECKS = 100
# PostgreSQL's codes for a lock and for a statement that took too long (alerts.limit_the_time).
TOO_LONG = {"55P03", "57014"}

Opener, Closer = aliased(User), aliased(User)


# --- One pack ---


def examine(session: Session, unit_code: str) -> ExaminedPackOut:
    """A pack with all that is known of its checks, also if nothing was ever wrong with it."""
    pack = session.execute(
        select(
            MedicineUnit.id,
            MedicineUnit.unit_code,
            MedicineUnit.batch_id,
            MedicineUnit.synced_at.is_not(None).label("on_ledger"),
            Medicine.code.label("medicine_code"),
            Medicine.brand_name,
            Medicine.generic_name,
            Medicine.strength,
            Medicine.dosage_form,
            MedicineBatch.batch_no,
            MedicineBatch.expiry_date,
            Organisation.msp_id.label("manufacturer_msp"),
        )
        .join(MedicineBatch, MedicineBatch.id == MedicineUnit.batch_id)
        .join(Medicine, Medicine.id == MedicineBatch.medicine_id)
        .join(Organisation, Organisation.id == Medicine.manufacturer_id)
        .where(MedicineUnit.unit_code == unit_code)
    ).one_or_none()
    if pack is None:
        raise ApiError(404, "NOT_FOUND", "no such unit")
    # Without the ledger's yes, a sale or a use may still be refused and removed.
    sale = session.execute(
        select(Organisation.msp_id.label("pharmacy_msp"), Sale.sold_at)
        .join(Organisation, Organisation.id == Sale.pharmacy_id)
        .join(BlockchainTransaction, BlockchainTransaction.id == Sale.id)
        .where(Sale.unit_id == pack.id, BlockchainTransaction.status == "COMMITTED")
    ).one_or_none()
    used_at = session.scalar(
        select(Redemption.redeemed_at)
        .join(BlockchainTransaction, BlockchainTransaction.id == Redemption.id)
        .where(Redemption.unit_id == pack.id, BlockchainTransaction.status == "COMMITTED")
    )
    # Before the cases: if one is closed meanwhile, no alert names a case that is not shown.
    raised = alerts_of(session, pack.id)
    checks, more_checks = checks_of(session, pack.id)
    return ExaminedPackOut(
        **{name: value for name, value in pack._mapping.items() if name != "id"},
        sale=PackSaleOut(**sale._mapping) if sale else None,
        used_at=used_at,
        open_alerts=[alert for alert in raised if alert.case_id is None],
        settled_alerts=[alert for alert in raised if alert.case_id is not None],
        checks=checks,
        more_checks=more_checks,
        cases=cases(session, MedicineUnit.id == pack.id),
    )


def alerts_of(session: Session, unit_id: uuid.UUID) -> list[AlertOut]:
    """The open ones by severity, then the settled ones by time. In one query, so that an alert
    that is being settled is not missed or shown twice."""
    settled_at = Investigation.closed_at
    rows = session.execute(
        select(
            SuspiciousActivity.rule_code.label("rule"),
            SuspiciousActivity.severity,
            SuspiciousActivity.evidence,
            SuspiciousActivity.anomaly_score,
            SuspiciousActivity.times,
            SuspiciousActivity.created_at.label("first_seen_at"),
            SuspiciousActivity.last_seen_at,
            SuspiciousActivity.investigation_id.label("case_id"),
        )
        .outerjoin(Investigation, Investigation.id == SuspiciousActivity.investigation_id)
        .where(SuspiciousActivity.unit_id == unit_id)
        .order_by(
            settled_at.desc().nulls_first(), alerts.SEVERITY_RANK, SuspiciousActivity.rule_code
        )
    )
    return [AlertOut(**row._mapping) for row in rows]


def checks_of(session: Session, unit_id: uuid.UUID) -> tuple[list[PackCheckOut], bool]:
    """The newest checks, and whether there are more."""
    rows = session.execute(alerts.newest_checks(unit_id).add_columns(ScanRecord.reference)).all()
    # In order of first appearance among the checks that are read, which are the newest 500. So a
    # device can have another letter later, once older checks are no longer among them.
    devices: dict[str, str] = {}
    for row in reversed(rows):
        # All checks without a device count as one device, as for the rules.
        devices.setdefault(row.device_hash or "", f"Device {letters(len(devices))}")
    shown = [
        PackCheckOut(
            checked_at=row.scanned_at,
            device=devices[row.device_hash or ""],
            stage=row.stage,
            code_result=row.code_result,
            result=row.result,
            reference=row.reference,
        )
        for row in rows[:SHOWN_CHECKS]
    ]
    return shown, len(rows) > SHOWN_CHECKS


def letters(number: int) -> str:
    """0 is A, 25 is Z, 26 is AA."""
    name = ""
    while number >= 0:
        name = ascii_uppercase[number % 26] + name
        number = number // 26 - 1
    return name


# --- Cases ---


def cases(session: Session, *conditions, limit: int | None = None, offset: int = 0):
    """The newest first."""
    rows = session.execute(
        select(
            Investigation.id,
            MedicineUnit.unit_code,
            Medicine.brand_name,
            MedicineBatch.batch_no,
            Investigation.status,
            Opener.email.label("opened_by"),
            Investigation.opened_at,
            Investigation.decision,
            Investigation.notes,
            Closer.email.label("closed_by"),
            Investigation.closed_at,
        )
        .join(MedicineUnit, MedicineUnit.id == Investigation.unit_id)
        .join(MedicineBatch, MedicineBatch.id == MedicineUnit.batch_id)
        .join(Medicine, Medicine.id == MedicineBatch.medicine_id)
        .join(Opener, Opener.id == Investigation.opened_by)
        .outerjoin(Closer, Closer.id == Investigation.closed_by)
        .where(*conditions)
        .order_by(Investigation.opened_at.desc(), Investigation.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [CaseOut(**row._mapping) for row in rows]


def list_cases(session: Session, status: str | None, limit: int, offset: int) -> list[CaseOut]:
    conditions = [Investigation.status == status] if status else []
    return cases(session, *conditions, limit=limit, offset=offset)


def audit(session: Session, actor: CurrentUser, action: str, case_id: uuid.UUID) -> None:
    # Without the decision and the notes: they are in the case.
    session.add(
        AuditLog(
            user_id=actor.id, action=action, entity_type="investigation", entity_id=str(case_id)
        )
    )


def open_case(session: Session, actor: CurrentUser, unit_code: str) -> CaseOut:
    """Also for a pack without alerts: a buyer or a pharmacy may have called."""
    unit = session.execute(
        select(MedicineUnit.id, MedicineUnit.synced_at).where(MedicineUnit.unit_code == unit_code)
    ).one_or_none()
    if unit is None:
        raise ApiError(404, "NOT_FOUND", "no such unit")
    # The ledger may still refuse it. It is then removed, which a case would prevent.
    if unit.synced_at is None:
        raise ApiError(409, "UNIT_NOT_READY", "the unit is not on the ledger yet")
    # The unique index decides between two requests at once: the second waits for the first.
    case_id = session.scalar(
        insert(Investigation)
        .values(unit_id=unit.id, opened_by=actor.id, status="OPEN")
        .on_conflict_do_nothing(index_elements=["unit_id"], index_where=text("status = 'OPEN'"))
        .returning(Investigation.id)
    )
    if case_id is None:
        raise ApiError(409, "CASE_OPEN", "the unit has an open case")
    audit(session, actor, "case.open", case_id)
    (result,) = cases(session, Investigation.id == case_id)
    session.commit()
    return result


def close_case(
    session: Session, actor: CurrentUser, case_id: uuid.UUID, closing: CaseClose
) -> CaseOut:
    try:
        return settle(session, actor, case_id, closing)
    except DBAPIError as error:
        if getattr(error.orig, "sqlstate", None) not in TOO_LONG:
            raise
        raise ApiError(
            409, "CONFLICT", "the unit is being checked at this moment; nothing was changed"
        ) from None


def settle(session: Session, actor: CurrentUser, case_id: uuid.UUID, closing: CaseClose) -> CaseOut:
    """The decision, and all open alerts of the pack with it, in one transaction."""
    unit_id = session.scalar(select(Investigation.unit_id).where(Investigation.id == case_id))
    if unit_id is None:
        raise ApiError(404, "NOT_FOUND", "no such case")
    alerts.limit_the_time(session)
    alerts.lock_pack(session, unit_id)
    # Read under the lock: another person may have closed it while we waited. The time is the
    # line between the checks that this case settles and those that count again. It is taken
    # before the checks are read: with a later one, a check stored in between would be neither.
    status, now = session.execute(
        select(Investigation.status, func.clock_timestamp()).where(Investigation.id == case_id)
    ).one()
    if status != "OPEN":
        raise ApiError(409, "CASE_CLOSED", "the case is already closed")
    # For checks that are stored but not judged yet. If this fails, the case stays open.
    alerts.judge_pack(session, unit_id, until=now)
    session.execute(
        update(SuspiciousActivity)
        .where(SuspiciousActivity.unit_id == unit_id, SuspiciousActivity.investigation_id.is_(None))
        .values(investigation_id=case_id)
        .execution_options(synchronize_session=False)
    )
    session.execute(
        update(Investigation)
        .where(Investigation.id == case_id)
        .values(
            status="CLOSED",
            decision=closing.decision,
            notes=closing.notes,
            closed_by=actor.id,
            closed_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    audit(session, actor, "case.close", case_id)
    (result,) = cases(session, Investigation.id == case_id)
    session.commit()
    return result
