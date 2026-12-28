"""What is known of one pack when its checks are judged."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Check:
    """One row of scan_records, with the same words."""

    at: datetime
    # One browser at one address. The same person can have several, so it is weak evidence.
    device: str
    stage: str
    code_result: str
    result: str


@dataclass(frozen=True)
class Pack:
    # In order of time.
    checks: Sequence[Check]
    sale_at: datetime | None
    used_at: datetime | None
    # None also if the pack is used but only the ledger knows of it: it holds no device.
    used_by: str | None
