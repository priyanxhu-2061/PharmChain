"""Judges a pack after each buyer's check that was stored, and keeps what it finds for the
regulator. The buyer's answer is known by then: nothing here may change it or hold it up for long.

The one thing for the buyer is unusual_activity(), a remark beside "passed".
"""

import logging
import uuid
from dataclasses import replace
from datetime import datetime
from functools import lru_cache
from threading import BoundedSemaphore, Lock

from sqlalchemy import Row, Select, and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.db import let_go, log_fault
from app.detection import features, forest
from app.detection.checks import Check, Pack
from app.detection.rules import Finding, judge, unusual_for
from app.models import (
    BlockchainTransaction,
    Investigation,
    Redemption,
    Sale,
    ScanRecord,
    SuspiciousActivity,
)

log = logging.getLogger(__name__)

MOST_CHECKS = 500
# In milliseconds, the longest wait for a lock, for one statement, and for all of them together.
# PostgreSQL ends the connection when the last one is over.
LOCK_MS, STATEMENT_MS, TRANSACTION_MS = 500, 1000, 2000
# So many packs are judged at once in this process, and so long is waited for a place. Each one
# holds a connection, also while it waits for a lock, and the other requests need theirs.
PLACES, PLACE_MS = 4, 500
# For each of the four statements that look for unusual activity. The buyer waits for them and for
# the judging, together less than 3 seconds.
REMARK_MS = 100

places = BoundedSemaphore(PLACES)

reading_the_model = Lock()


def after_check(session: Session, unit_id: uuid.UUID) -> None:
    """For a check that is committed. In a transaction of its own, which it ends. Never raises,
    and leaves the session usable. Without a free place the pack is judged at its next check."""
    # Before the session is touched: from its first statement on it has a connection.
    if not places.acquire(timeout=PLACE_MS / 1000):
        log.error("a pack was not judged: too many at once")
        return
    try:
        limit_the_time(session)
        lock_pack(session, unit_id)
        judge_pack(session, unit_id)
        session.commit()
    except Exception as error:
        let_go(session, error, "a pack was not judged")
    finally:
        places.release()


def limit_the_time(session: Session) -> None:
    """For this transaction only."""
    session.execute(
        select(
            func.set_config("lock_timeout", str(LOCK_MS), True),
            func.set_config("statement_timeout", str(STATEMENT_MS), True),
            func.set_config("transaction_timeout", str(TRANSACTION_MS), True),
        )
    )


def lock_pack(session: Session, unit_id: uuid.UUID) -> None:
    """Until the transaction ends, nobody else judges this pack or closes a case of it. Take it
    first, in a statement of its own: what is read after it includes all that the one before has
    stored."""
    # Half of a random ID. Two packs with the same half would only wait for each other.
    number = int.from_bytes(unit_id.bytes[:8], signed=True)
    session.execute(select(func.pg_advisory_xact_lock(number)))


def judge_pack(session: Session, unit_id: uuid.UUID) -> None:
    """Raises what the pack's checks since its last closed case give reason for, as at the newest
    of them. Needs lock_pack(). Does not commit."""
    pack = load_pack(session, unit_id)
    since = last_closed(session, unit_id)
    if since is not None:
        # The rules could leave them out themselves, but the score has no "since".
        # Known limit: a check that began before the case was closed and was committed after it
        # has an earlier time, so it is left out although nobody saw it.
        pack = replace(pack, checks=[check for check in pack.checks if check.at > since])
    if not pack.checks:
        return
    # The database's clock, which also decides the order of the checks.
    now = pack.checks[-1].at
    found = judge(pack, now)
    score, version = score_of(pack, now)
    if score is not None and score > model().limit:
        # Without evidence: a number of checks would be new at every harmless check.
        found.append(Finding("SCORE", "LOW", {}))
    raise_alerts(session, unit_id, found, now)
    keep_score(session, unit_id, score, version)


# --- For the buyer ---


def unusual_activity(session: Session, unit_id: uuid.UUID, device: str) -> bool:
    """Whether the buyer whose device used the code of this pack is told of unusual activity.
    Needs the row of the use, and answers for its moment, so that the answer stays the same later.

    Never raises: without an answer it is False. Leaves the caller's transaction as it was. Only if
    the connection is lost does that one fail, at its next statement."""
    try:
        # Always undone, because this only reads. With it goes the time limit.
        savepoint = session.begin_nested()
        try:
            session.execute(select(func.set_config("statement_timeout", str(REMARK_MS), True)))
            used_at, closed_at, decision = moment_of_use(session, unit_id)
            pack = load_pack(session, unit_id, until=used_at)
        finally:
            savepoint.rollback()
        return decision == "SUSPECTED_COPY" or unusual_for(pack, device, used_at, closed_at)
    except Exception as error:
        log_fault(error, "unusual activity was not looked for")
        return False


def moment_of_use(session: Session, unit_id: uuid.UUID) -> Row:
    """When the code was used, and the end and the decision of the last case closed by then."""
    return session.execute(
        select(Redemption.redeemed_at, Investigation.closed_at, Investigation.decision)
        .outerjoin(
            Investigation,
            and_(
                Investigation.unit_id == Redemption.unit_id,
                Investigation.closed_at <= Redemption.redeemed_at,
            ),
        )
        .where(Redemption.unit_id == unit_id)
        .order_by(Investigation.closed_at.desc())
        .limit(1)
    ).one()


# --- What is read ---


def newest_checks(unit_id: uuid.UUID, until: datetime | None = None) -> Select:
    checks = (
        select(
            ScanRecord.scanned_at,
            ScanRecord.device_hash,
            ScanRecord.stage,
            ScanRecord.code_result,
            ScanRecord.result,
        )
        .where(ScanRecord.unit_id == unit_id)
        .order_by(ScanRecord.scanned_at.desc(), ScanRecord.id.desc())
        .limit(MOST_CHECKS)
    )
    return checks if until is None else checks.where(ScanRecord.scanned_at <= until)


def load_pack(session: Session, unit_id: uuid.UUID, until: datetime | None = None) -> Pack:
    """The pack as the rules see it, with its newest checks, or the newest ones up to a moment."""
    rows = session.execute(newest_checks(unit_id, until)).all()
    # Without the ledger's yes, a sale or a use may still be refused and removed.
    sale_at = session.scalar(
        select(Sale.sold_at)
        .join(BlockchainTransaction, BlockchainTransaction.id == Sale.id)
        .where(Sale.unit_id == unit_id, BlockchainTransaction.status == "COMMITTED")
    )
    use = session.execute(
        select(Redemption.redeemed_at, Redemption.device_hash)
        .join(BlockchainTransaction, BlockchainTransaction.id == Redemption.id)
        .where(Redemption.unit_id == unit_id, BlockchainTransaction.status == "COMMITTED")
    ).one_or_none()
    return Pack(
        checks=[
            # All checks without a device count as one device.
            Check(row.scanned_at, row.device_hash or "", row.stage, row.code_result, row.result)
            for row in reversed(rows)
        ],
        sale_at=sale_at,
        used_at=use.redeemed_at if use else None,
        used_by=use.device_hash if use else None,
    )


def last_closed(session: Session, unit_id: uuid.UUID) -> datetime | None:
    """Checks up to then are settled."""
    return session.scalar(
        select(func.max(Investigation.closed_at)).where(Investigation.unit_id == unit_id)
    )


# --- The score ---


def model() -> forest.Forest | None:
    """None if the file cannot be used. Read once, and so also logged once."""
    # Without the lock, two first checks at the same moment would both read it.
    with reading_the_model:
        return read_model()


@lru_cache(maxsize=1)
def read_model() -> forest.Forest | None:
    try:
        return forest.load(forest.MODEL)
    except Exception as error:
        log.error("no anomaly score, the model cannot be used: %s", type(error).__name__)
        return None


def score_of(pack: Pack, now: datetime) -> tuple[float | None, str | None]:
    """The score and the version of its model, or neither: the rules do not need it."""
    trained = model()
    if trained is None:
        return None, None
    try:
        return trained.score(features.of(pack, now)), trained.version
    except Exception as error:
        # The class name only: a message could quote data.
        log.error("a pack has no anomaly score: %s", type(error).__name__)
        return None, None


# --- What is stored ---


def raise_alerts(session: Session, unit_id: uuid.UUID, found: list[Finding], now: datetime) -> None:
    """One open alert for each rule. One with the same evidence is left alone: most rules go on
    applying at every later check, however harmless. One that no longer applies stays, for a
    person to settle."""
    if not found:
        return
    new = insert(SuspiciousActivity).values(
        [
            {
                "unit_id": unit_id,
                "rule_code": finding.rule,
                "severity": finding.severity,
                "evidence": finding.evidence,
                "created_at": now,
                "last_seen_at": now,
            }
            for finding in found
        ]
    )
    session.execute(
        new.on_conflict_do_update(
            index_elements=["unit_id", "rule_code"],
            index_where=SuspiciousActivity.investigation_id.is_(None),
            set_={
                "evidence": new.excluded.evidence,
                "times": SuspiciousActivity.times + 1,
                "last_seen_at": new.excluded.last_seen_at,
            },
            where=SuspiciousActivity.evidence != new.excluded.evidence,
        )
    )


def keep_score(
    session: Session, unit_id: uuid.UUID, score: float | None, version: str | None
) -> None:
    """All open alerts of a pack show its latest score, because the list is ordered by it."""
    session.execute(
        update(SuspiciousActivity)
        .where(
            SuspiciousActivity.unit_id == unit_id,
            SuspiciousActivity.investigation_id.is_(None),
            or_(
                SuspiciousActivity.anomaly_score.is_distinct_from(score),
                SuspiciousActivity.model_version.is_distinct_from(version),
            ),
        )
        .values(anomaly_score=score, model_version=version)
        .execution_options(synchronize_session=False)
    )
