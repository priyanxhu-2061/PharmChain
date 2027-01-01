"""Phase 7 measures simulated packs with its own, faster replay (ml/replay.py). Here the application
judges some of the same packs, check by check, and must have the same alerts open after each one."""

import hashlib
import json
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import update
from test_alerts import JudgedPack

from app.models import Redemption, Sale, ScanRecord, SuspiciousActivity
from app.services import alerts
from app.services.effects import RECORD_SALE, REDEEM

FILE = json.loads((Path(__file__).parents[2] / "docs" / "replay-vectors.json").read_text())
PACKS = FILE["packs"]
# Where the evidence of each rule has its count. SCORE has no evidence.
COUNTS = {
    "R1": "already_used",
    "R2": "no_sale",
    "R3": "wrong_codes",
    "R4": "devices",
    "R5": "scans",
    "R6": "scans_after_use",
}


@pytest.fixture
def pack(live):
    return JudgedPack(live)


def device_hash(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()


def happened(pack: JudgedPack, simulated: dict, at: datetime) -> None:
    """The sale and the use, once each, as soon as they are not later than this check."""
    for table, function_name, when, values in (
        (Sale, RECORD_SALE, "sale_at", lambda time: {"sold_at": time}),
        (
            Redemption,
            REDEEM,
            "used_at",
            lambda time: {"redeemed_at": time, "device_hash": device_hash(simulated["used_by"])},
        ),
    ):
        time = simulated[when] and datetime.fromisoformat(simulated[when])
        if time and time <= at and not pack.rows(table):
            row_id = pack.record(function_name, "COMMITTED")
            pack.db.execute(update(table).where(table.id == row_id).values(values(time)))
            pack.db.commit()


def described(alert: SuspiciousActivity, times: list[datetime]) -> dict:
    """As the file has it. Raises if an alert has a time that is not that of a check."""
    rule = alert.rule_code
    return {
        "severity": alert.severity,
        "value": alert.evidence[COUNTS[rule]] if rule in COUNTS else None,
        "raised_at": times.index(alert.created_at) + 1,
        "last_seen_at": times.index(alert.last_seen_at) + 1,
        "times": alert.times,
    }


@pytest.mark.parametrize("simulated", PACKS, ids=[f"pack {each['number']}" for each in PACKS])
def test_the_application_has_the_alerts_that_the_replay_expects(pack, simulated):
    assert alerts.model().version == FILE["model"]
    times = []
    for number, check in enumerate(simulated["checks"], 1):
        times.append(datetime.fromisoformat(check["at"]))
        happened(pack, simulated, times[-1])
        pack.db.add(
            ScanRecord(
                unit_id=pack.unit_id, submitted_code="U", device_hash=device_hash(check["device"]),
                stage=check["stage"], code_result=check["code_result"], result=check["result"],
                reference=f"{number:08}", scanned_at=times[-1],
            )
        )  # fmt: skip
        pack.db.commit()
        alerts.lock_pack(pack.db, pack.unit_id)
        alerts.judge_pack(pack.db, pack.unit_id)
        pack.db.commit()
        found = pack.alerts()
        assert {rule: described(alert, times) for rule, alert in found.items()} == check["open"]
        for alert in found.values():
            assert alert.anomaly_score == pytest.approx(check["score"], abs=1e-8)


def test_the_file_has_what_it_is_for():
    # An empty file would pass everything above.
    raised = {rule for pack in PACKS for check in pack["checks"] for rule in check["open"]}
    assert raised == {*COUNTS, "SCORE"}
    assert len(PACKS) == 20 and len({pack["attack"] for pack in PACKS}) == 4
