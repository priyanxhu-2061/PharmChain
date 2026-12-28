"""The rules R1 to R7. They describe a pack at one moment: a rule with a time window stops applying
when its checks are too old. A raised rule is a reason to look, and no proof of a copy.
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from app.detection.checks import Check, Pack

# The limits, as the design fixed them before any result was seen. R1, R2, R6 and R7 need one check.
WRONG_CODES, WRONG_CODE_HOURS = 3, 24
DEVICES = 4
SCANS, SCAN_MINUTES = 6, 10


@dataclass(frozen=True)
class Finding:
    rule: str
    severity: str
    # Counts only, never a device: it is stored and shown to the regulator.
    evidence: dict[str, int]


def judge(pack: Pack, now: datetime, since: datetime | None = None) -> list[Finding]:
    """The rules that apply at `now`. Only checks after `since` and up to `now` count."""
    checks = [
        check for check in pack.checks if check.at <= now and (since is None or since < check.at)
    ]
    last_hours = _from(now - timedelta(hours=WRONG_CODE_HOURS), checks)
    last_minutes = _from(now - timedelta(minutes=SCAN_MINUTES), checks)

    already_used = _told(checks, "ALREADY_USED")
    no_sale = _told(checks, "NO_SALE")
    wrong_codes = count_wrong_codes(last_hours)
    devices = count_devices(checks)
    scans = sum(check.stage == "SCAN" for check in last_minutes)
    after_use = count_scans_after_use(pack, checks)
    mismatches = _told(checks, "RECORD_MISMATCH")

    rules = [
        (already_used >= 1, Finding("R1", "HIGH", {"already_used": already_used})),
        (no_sale >= 1, Finding("R2", "HIGH", {"no_sale": no_sale})),
        (
            wrong_codes >= WRONG_CODES,
            Finding("R3", "MEDIUM", {"wrong_codes": wrong_codes, "hours": WRONG_CODE_HOURS}),
        ),
        (devices >= DEVICES, Finding("R4", "MEDIUM", {"devices": devices})),
        (scans >= SCANS, Finding("R5", "LOW", {"scans": scans, "minutes": SCAN_MINUTES})),
        (after_use >= 1, Finding("R6", "LOW", {"scans_after_use": after_use})),
        (mismatches >= 1, Finding("R7", "HIGH", {"record_mismatches": mismatches})),
    ]
    return [finding for applies, finding in rules if applies]


def unusual_for(pack: Pack, device: str, now: datetime, since: datetime | None = None) -> bool:
    """Whether the buyer with this device is told of unusual activity. `now` is the moment at
    which the code is used: what happens later is not part of it."""
    # The buyer may have typed badly, or asked before the sale was recorded, as we advise. Such
    # checks of their own must not warn them.
    others = replace(pack, checks=[check for check in pack.checks if check.device != device])
    by_others = {finding.rule for finding in judge(others, now, since)}
    by_all = {finding.rule for finding in judge(pack, now, since)}
    return bool(by_others & {"R2", "R3"}) or "R4" in by_all


# The features count with these three too.


def count_wrong_codes(checks: Iterable[Check]) -> int:
    return sum(check.code_result == "WRONG" for check in checks)


def count_devices(checks: Iterable[Check]) -> int:
    return len({check.device for check in checks})


def count_scans_after_use(pack: Pack, checks: Iterable[Check]) -> int:
    """Scans by another device than the one that used the code. 0 if that one is not known:
    otherwise the buyer's own scans would count against the pack."""
    if pack.used_at is None or pack.used_by is None:
        return 0
    return sum(
        check.stage == "SCAN" and check.at > pack.used_at and check.device != pack.used_by
        for check in checks
    )


def _from(start: datetime, checks: Iterable[Check]) -> list[Check]:
    return [check for check in checks if check.at >= start]


def _told(checks: Iterable[Check], result: str) -> int:
    return sum(check.result == result for check in checks)
