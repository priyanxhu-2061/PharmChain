"""The numbers that the anomaly score is worked out from. A trained model depends on every one of
them: after a change here it must be trained again.
"""

from datetime import datetime, timedelta
from itertools import pairwise
from math import log1p
from statistics import median

from app.detection.checks import Pack
from app.detection.rules import count_devices, count_scans_after_use, count_wrong_codes

NAMES: tuple[str, ...] = (
    "scans",
    "median_gap",
    "shortest_gap",
    "wrong_codes",
    "devices",
    "scans_after_use",
    "hours_since_sale",
    "no_sale",
)
HOUR = timedelta(hours=1)
# Stands for "no second check". Long, because a short gap is what looks unusual.
NO_GAP = timedelta(days=90) / HOUR


def of(pack: Pack, now: datetime) -> list[float]:
    """The values in the order of NAMES, from what was known at `now`."""
    known = [check for check in pack.checks if check.at <= now]
    # The gaps need the order of time, whatever order the caller has read them in.
    checks = sorted(known, key=lambda check: check.at)
    gaps = [(later.at - earlier.at) / HOUR for earlier, later in pairwise(checks)] or [NO_GAP]
    sold = pack.sale_at is not None and pack.sale_at <= now
    amounts = [
        len(checks),  # of both stages, as the gaps are
        median(gaps),
        min(gaps),
        count_wrong_codes(checks),
        count_devices(checks),
        count_scans_after_use(pack, checks),
        (now - pack.sale_at) / HOUR if sold else 0,
    ]
    # The logarithm, so that 1 and 2 checks differ more than 101 and 102.
    return [*map(log1p, amounts), 0.0 if sold else 1.0]
