"""The rules that judge the checks of one pack. No database."""

import ast
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app import detection
from app.detection.checks import Check, Pack
from app.detection.rules import judge, unusual_for

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
TICK = timedelta(microseconds=1)
DAY = timedelta(hours=24)
TEN_MINUTES = timedelta(minutes=10)
BUYER, OTHER = "a" * 64, "b" * 64


def scan(ago: timedelta, device: str = BUYER, result: str = "READY") -> Check:
    return Check(NOW - ago, device, "SCAN", "NONE", result)


def right(ago: timedelta, result: str, device: str = BUYER) -> Check:
    return Check(NOW - ago, device, "REDEEM", "RIGHT", result)


def wrong(ago: timedelta, device: str = BUYER) -> Check:
    return Check(NOW - ago, device, "REDEEM", "WRONG", "WRONG_CODE")


def pack(*checks: Check, used_ago: timedelta | None = None, used_by: str | None = None) -> Pack:
    return Pack(
        sorted(checks, key=lambda check: check.at),
        sale_at=None,
        used_at=None if used_ago is None else NOW - used_ago,
        used_by=used_by,
    )


def raised(judged: Pack, since: datetime | None = None) -> dict[str, tuple[str, dict[str, int]]]:
    return {found.rule: (found.severity, found.evidence) for found in judge(judged, NOW, since)}


def hours(count: float) -> timedelta:
    return timedelta(hours=count)


def test_a_pack_without_checks_raises_nothing():
    assert judge(pack(), NOW) == []


def test_an_entry_that_was_not_compared_raises_nothing():
    # Too many wrong codes before it: the code was not looked at.
    late = [Check(NOW - hours(1), BUYER, "REDEEM", "NONE", "TRY_LATER")] * 6
    assert judge(pack(*late), NOW) == []


def test_an_honest_path_raises_nothing():
    honest = pack(
        scan(hours(3)),
        wrong(hours(2.5)),
        right(hours(2), "PASSED"),
        scan(hours(1)),
        right(hours(1), "ALREADY_CHECKED"),
        used_ago=hours(2),
        used_by=BUYER,
    )
    assert judge(honest, NOW) == []


# --- R1, R2 and R7: one check is enough, however old it is ---


@pytest.mark.parametrize(
    ("result", "rule", "evidence"),
    [
        ("ALREADY_USED", "R1", {"already_used": 1}),
        ("NO_SALE", "R2", {"no_sale": 1}),
    ],
)
def test_one_right_code_with_this_result_is_enough(result, rule, evidence):
    assert raised(pack(right(hours(5000), result))) == {rule: ("HIGH", evidence)}


@pytest.mark.parametrize("result", ["WAITING", "ALREADY_CHECKED", "PASSED", "RECALLED"])
def test_a_right_code_with_another_result_raises_nothing(result):
    assert raised(pack(right(hours(1), result))) == {}


@pytest.mark.parametrize("stage", ["SCAN", "REDEEM"])
def test_one_record_that_does_not_match_raises_r7(stage):
    check = Check(NOW - hours(5000), BUYER, stage, "NONE", "RECORD_MISMATCH")
    assert raised(pack(check)) == {"R7": ("HIGH", {"record_mismatches": 1})}


# --- R3: wrong codes ---


def test_r3_needs_three_wrong_codes():
    two = [wrong(hours(1)), wrong(hours(2))]
    assert raised(pack(*two)) == {}
    assert raised(pack(*two, wrong(hours(3)))) == {
        "R3": ("MEDIUM", {"wrong_codes": 3, "hours": 24})
    }


def test_r3_looks_back_24_hours():
    two = [wrong(hours(1)), wrong(hours(2))]
    assert "R3" in raised(pack(*two, wrong(DAY)))
    assert raised(pack(*two, wrong(DAY + TICK))) == {}


# --- R4: devices ---


def test_r4_needs_four_devices_at_any_time():
    three = [scan(hours(1), "1"), scan(hours(2), "2"), scan(hours(3), "3")]
    assert raised(pack(*three, scan(hours(4), "3"))) == {}
    assert raised(pack(*three, scan(hours(5000), "4"))) == {"R4": ("MEDIUM", {"devices": 4})}


# --- R5: scans in a short time ---


def test_r5_needs_six_scans_of_the_label():
    five = [scan(timedelta(minutes=each)) for each in range(5)]
    assert raised(pack(*five)) == {}
    # A code that is entered is no scan.
    assert raised(pack(*five, right(TEN_MINUTES, "PASSED"))) == {}
    assert raised(pack(*five, scan(timedelta(minutes=5)))) == {
        "R5": ("LOW", {"scans": 6, "minutes": 10})
    }


def test_r5_looks_back_10_minutes():
    five = [scan(timedelta(minutes=each)) for each in range(5)]
    assert "R5" in raised(pack(*five, scan(TEN_MINUTES)))
    assert raised(pack(*five, scan(TEN_MINUTES + TICK))) == {}


# --- R6: scans after the use ---


def test_r6_is_a_scan_by_another_device_after_the_use():
    use = {"used_ago": hours(10), "used_by": BUYER}
    assert raised(pack(scan(hours(9), OTHER), **use)) == {"R6": ("LOW", {"scans_after_use": 1})}
    assert raised(pack(scan(hours(9), BUYER), **use)) == {}
    assert raised(pack(scan(hours(10), OTHER), **use)) == {}
    assert raised(pack(scan(hours(11), OTHER), **use)) == {}


def test_r6_does_not_count_an_entered_code():
    use = {"used_ago": hours(10), "used_by": BUYER}
    assert raised(pack(wrong(hours(9), OTHER), **use)) == {}


def test_r6_needs_to_know_the_use_and_its_device():
    assert raised(pack(scan(hours(9), OTHER))) == {}
    assert raised(pack(scan(hours(9), OTHER), used_ago=hours(10))) == {}


# --- Which checks count ---

EACH_RULE = {
    "R1": [right(hours(1), "ALREADY_USED")],
    "R2": [right(hours(1), "NO_SALE")],
    "R3": [wrong(hours(1))] * 3,
    "R4": [scan(hours(1), device) for device in "1234"],
    "R5": [scan(timedelta(minutes=1))] * 6,
    "R6": [scan(hours(1), OTHER)],
    "R7": [scan(hours(1), result="RECORD_MISMATCH")],
}


@pytest.mark.parametrize("rule", EACH_RULE)
def test_only_checks_after_since_and_up_to_now_count(rule):
    judged = pack(*EACH_RULE[rule], used_ago=hours(100), used_by=BUYER)
    first, last = judged.checks[0].at, judged.checks[-1].at

    def rules(now: datetime, since: datetime | None = None) -> set[str]:
        return {found.rule for found in judge(judged, now, since)}

    assert rule in rules(last)
    assert rule not in rules(last - TICK)
    assert rule in rules(last, since=first - TICK)
    assert rule not in rules(last, since=first)


def test_all_rules_together_are_in_order_and_show_numbers_only():
    everything = [check for checks in EACH_RULE.values() for check in checks]
    found = judge(pack(*everything, used_ago=hours(100), used_by=BUYER), NOW)
    assert [each.rule for each in found] == list(EACH_RULE)
    assert {type(value) for each in found for value in each.evidence.values()} == {int}


# --- What the buyer is told ---


def unusual(*checks: Check, since: datetime | None = None) -> bool:
    return unusual_for(pack(*checks), BUYER, NOW, since)


def test_a_buyer_who_had_the_sale_recorded_is_not_warned():
    asked_too_early = [scan(hours(3)), right(hours(3), "NO_SALE"), scan(hours(1))]
    assert not unusual(*asked_too_early)
    # The regulator still sees it.
    assert "R2" in raised(pack(*asked_too_early))


def test_a_code_that_another_device_used_before_the_sale_is_unusual():
    assert unusual(right(hours(3), "NO_SALE", OTHER))


def test_wrong_codes_of_other_devices_are_unusual_and_own_ones_are_not():
    assert not unusual(*[wrong(hours(1))] * 3)
    assert not unusual(wrong(hours(1)), *[wrong(hours(1), OTHER)] * 2)
    assert unusual(*[wrong(hours(1), OTHER)] * 3)
    assert unusual(wrong(hours(1), "1"), wrong(hours(1), "2"), wrong(hours(1), "3"))
    assert not unusual(*[wrong(DAY + TICK, OTHER)] * 3)


def test_four_devices_are_unusual_with_the_buyers_own_among_them():
    others = [scan(hours(1), device) for device in "123"]
    assert not unusual(*others)
    assert unusual(*others, scan(hours(1)))


@pytest.mark.parametrize("rule", ["R1", "R5", "R6", "R7"])
def test_the_other_rules_never_matter_to_the_buyer(rule):
    checks = [Check(c.at, OTHER, c.stage, c.code_result, c.result) for c in EACH_RULE[rule]]
    judged = pack(*checks, used_ago=hours(100), used_by=BUYER)
    assert rule in raised(judged)
    assert not unusual_for(judged, BUYER, NOW)


def test_for_the_buyer_too_only_checks_after_since_and_up_to_now_count():
    check = right(hours(1), "NO_SALE", OTHER)
    assert unusual(check, since=check.at - TICK)
    assert not unusual(check, since=check.at)
    assert not unusual_for(pack(check), BUYER, check.at - TICK)
    devices = EACH_RULE["R4"]
    assert not unusual(*devices, since=devices[0].at)


# --- The package itself ---


FILES = sorted(Path(detection.__file__).parent.rglob("*.py"))


def imported(file: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(file.read_text())):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add("." * node.level + (node.module or ""))
    return names


def called(file: Path) -> set[str]:
    """The last part of each name that is called: "now" for datetime.now()."""
    calls = [node.func for node in ast.walk(ast.parse(file.read_text())) if type(node) is ast.Call]
    return {getattr(func, "attr", getattr(func, "id", "")) for func in calls}


def test_the_package_imports_only_itself_and_the_standard_library():
    assert {"checks.py", "features.py", "rules.py"} <= {file.name for file in FILES}
    foreign = {
        name
        for name in set().union(*map(imported, FILES))
        if name.split(".")[0] not in sys.stdlib_module_names
        and name != "app.detection"
        and not name.startswith("app.detection.")
    }
    assert foreign == set()


@pytest.mark.parametrize("file", FILES, ids=lambda file: file.name)
def test_the_package_reads_no_clock(file):
    # The time is an argument. Otherwise the simulator could not judge a pack at another moment.
    assert not called(file) & {"now", "utcnow", "today"}
    assert "time" not in imported(file)
