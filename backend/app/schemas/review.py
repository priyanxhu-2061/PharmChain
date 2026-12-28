"""Alerts, the checks of a pack and cases, as the regulator sees them. No answer holds a device or
its hash."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BeforeValidator

from app.schemas.auth import Input, Output
from app.schemas.catalogue import Code, text
from app.schemas.shipments import a_remark, line_feeds
from app.schemas.verify import CheckResult

Severity = Literal["HIGH", "MEDIUM", "LOW"]
# A rule of app/detection/rules.py, or SCORE.
Rule = Literal["R1", "R2", "R3", "R4", "R5", "R6", "R7", "SCORE"]
Decision = Literal["NO_COPY_FOUND", "SUSPECTED_COPY", "INCONCLUSIVE"]
CaseStatus = Literal["OPEN", "CLOSED"]
# As a Remark, only longer: it is stored here alone, and no hash of it is on the ledger.
Notes = Annotated[text(2000, AfterValidator(a_remark)), BeforeValidator(line_feeds)]


class CaseCreate(Input):
    unit_code: Code


class CaseClose(Input):
    decision: Decision
    notes: Notes


class CaseOut(Output):
    id: uuid.UUID
    unit_code: str
    brand_name: str
    batch_no: str
    status: CaseStatus
    # Email addresses of users of the regulator.
    opened_by: str
    opened_at: datetime
    # These four are None while the case is open.
    decision: Decision | None
    notes: str | None
    closed_by: str | None
    closed_at: datetime | None


class PackBase(Output):
    """From our record alone. The pack's history compares it with the ledger."""

    unit_code: str
    medicine_code: str
    brand_name: str
    strength: str
    batch_no: str


class AlertedPackOut(PackBase):
    """A pack with its open alerts."""

    # The highest one.
    severity: Severity
    # The most severe first.
    rules: list[Rule]
    # From a model of simulated behaviour. It orders the list and proves nothing. None if it could
    # not be worked out.
    anomaly_score: float | None
    # Of the checks with the first and the latest evidence.
    first_seen_at: datetime
    last_seen_at: datetime
    case_open: bool


class AlertOut(Output):
    rule: Rule
    severity: Severity
    # Numbers only, such as {"wrong_codes": 3, "hours": 24}. Which ones depends on the rule.
    evidence: dict[str, int]
    # As above. All open alerts of a pack have the same one, a settled alert the one it had then.
    anomaly_score: float | None
    # How often the evidence was new.
    times: int
    first_seen_at: datetime
    last_seen_at: datetime
    # The case that settled it. None while it is open.
    case_id: uuid.UUID | None


class PackSaleOut(Output):
    pharmacy_msp: str
    sold_at: datetime


class PackCheckOut(Output):
    checked_at: datetime
    # "Device A" and so on, for this pack and this answer only (services/investigations.py).
    device: str
    stage: Literal["SCAN", "REDEEM"]
    # NONE: no code was compared.
    code_result: Literal["NONE", "RIGHT", "WRONG"]
    # What the buyer was told.
    result: CheckResult
    # What the buyer can quote.
    reference: str


class ExaminedPackOut(PackBase):
    # For a recall of the batch.
    batch_id: uuid.UUID
    generic_name: str
    dosage_form: str
    expiry_date: date
    manufacturer_msp: str
    # By our record. A pack that is not there yet cannot have a case.
    on_ledger: bool
    # Both None also while the ledger has not confirmed them.
    sale: PackSaleOut | None
    # When the scratch code was used.
    used_at: datetime | None
    # The most severe first.
    open_alerts: list[AlertOut]
    # The latest first.
    settled_alerts: list[AlertOut]
    # The newest 100, the newest first.
    checks: list[PackCheckOut]
    # There are older ones, which are not shown.
    more_checks: bool
    # The newest first.
    cases: list[CaseOut]


class FoundCheckOut(Output):
    # As the label names it.
    unit_code: str
    # False if we have no such pack: not registered, or refused by the ledger and removed.
    pack_known: bool
    checked_at: datetime
    result: CheckResult
