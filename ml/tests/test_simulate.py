"""The simulator: what each assumption does to the checks. Only seeds from 1 to 99 are run here, so
that no pack that a rule or the model is judged on is ever looked at.

Each share is measured with all others switched off. Nothing here asks what a rule or the model
says about a pack.
"""

import ast
from collections import Counter
from dataclasses import fields, replace
from datetime import datetime, timedelta
from math import sqrt
from pathlib import Path

import pytest

import simulate
from simulate import Simulated, Step, answered, run

ASSUMED = simulate.load()
# Every buyer checks once: one scan, then the right code. No pack is copied.
PLAIN = replace(
    ASSUMED,
    copied_packs=0,
    buyers_who_check=1,
    buyers_who_only_scan=0,
    another_scan=0,
    typing_mistake=0,
    buyers_who_check_again=0,
    new_device_when_checking_again=0,
    family_scans=0,
    sale_not_recorded=0,
    sale_recorded_later=0,
    scanned_before_sale=0,
    late_first_checks=0,
)
MINUTE, HOUR, DAY = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)


def packs(assumed: simulate.Assumptions, seed: int = 1) -> list[Simulated]:
    return run(replace(assumed, packs=10_000), seed)


def results(each: Simulated, device: str | None = None) -> list[str]:
    return [check.result for check in each.pack.checks if device in (None, check.device)]


def devices(each: Simulated) -> list[str]:
    return [check.device for check in each.pack.checks]


def first_check(each: Simulated, device: str) -> timedelta:
    """From the genuine sale to the first check by this device."""
    return next(c.at for c in each.pack.checks if c.device == device) - each.pack.sale_at


def only(attack: str) -> simulate.Assumptions:
    return replace(PLAIN, packs=500, copied_packs=1, attacks={attack: 1})


# --- The file and the seeds ---


def test_the_ranges_of_seeds_do_not_overlap():
    assert simulate.seeds("training") == range(1000, 1100)
    assert simulate.seeds("tuning") == range(2000, 2100)
    assert simulate.seeds("test") == range(3000, 3100)


def test_a_missing_or_unknown_assumption_is_refused(tmp_path):
    text = simulate.FILE.read_text()
    for changed in (
        text.replace("typing_mistake", "typing_mistakes"),
        text.replace("typing_mistake = 0.08", ""),
        text.replace("LABEL_ONLY = 0.40", "LABEL = 0.40"),
    ):
        file = tmp_path / "assumptions.toml"
        file.write_text(changed)
        with pytest.raises((TypeError, ValueError)):
            simulate.load(file)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("typing_mistake = 0.08", "typing_mistake = 8.0"),
        ("typing_mistake = 0.08", "typing_mistake = -0.08"),
        ("typing_mistake = 0.08", "typing_mistake = nan"),
        ("LABEL_ONLY = 0.40", "LABEL_ONLY = 0.50"),  # together 1.1
        ("LABEL_ONLY = 0.40", "LABEL_ONLY = -0.40"),
        ("COPY_CHECKED_FIRST = 0.20", "COPY_CHECKED_FIRST = 0.10"),
    ],
)
def test_shares_that_cannot_be_are_refused(tmp_path, old, new):
    text = simulate.FILE.read_text()
    assert old in text
    file = tmp_path / "assumptions.toml"
    file.write_text(text.replace(old, new))
    with pytest.raises(ValueError):
        simulate.load(file)


def test_the_same_seed_gives_the_same_packs_and_another_seed_others():
    few = replace(ASSUMED, packs=200)
    assert run(few, 1) == run(few, 1)
    assert run(few, 1) != run(few, 2)


def test_the_number_of_packs_and_what_is_said_of_each():
    simulated = run(ASSUMED, 1)
    assert len(simulated) == ASSUMED.packs
    for each in simulated:
        assert each.copied == (each.attack is not None)


# --- Shares ---


def near(expected: float) -> object:
    """Within four standard deviations of a share that is counted among 10,000 packs. A fixed
    distance would be too wide for the small shares."""
    return pytest.approx(expected, abs=4 * sqrt(expected * (1 - expected) / 10_000))


def share(simulated: list[Simulated], holds) -> float:
    return sum(map(holds, simulated)) / len(simulated)


SHARES = [
    ("copied_packs", lambda each: each.copied),
    ("buyers_who_check", lambda each: "buyer" in devices(each)),
    ("buyers_who_only_scan", lambda each: results(each) == ["READY"]),
    ("another_scan", lambda each: results(each).count("READY") >= 2),
    ("typing_mistake", lambda each: "WRONG_CODE" in results(each)),
    ("buyers_who_check_again", lambda each: "ALREADY_CHECKED" in results(each)),
    ("family_scans", lambda each: "family of buyer" in devices(each)),
    ("sale_not_recorded", lambda each: "NO_SALE" in results(each)),
    ("scanned_before_sale", lambda each: "somebody before the sale" in devices(each)),
]


@pytest.mark.parametrize(("name", "holds"), SHARES, ids=[name for name, _ in SHARES])
def test_a_share_is_near_its_assumption(name, holds):
    changed = replace(PLAIN, **{name: getattr(ASSUMED, name)})
    assert share(packs(changed), holds) == near(getattr(ASSUMED, name))
    # Without it, it never happens.
    assert share(packs(replace(PLAIN, **{name: 0})), holds) == 0


def test_the_share_of_new_devices_and_of_late_records():
    again = replace(PLAIN, buyers_who_check_again=1)
    changed = replace(again, new_device_when_checking_again=ASSUMED.new_device_when_checking_again)
    found = share(packs(changed), lambda each: "buyer, new device" in devices(each))
    assert found == near(0.20)

    missing = replace(PLAIN, sale_not_recorded=1, sale_recorded_later=ASSUMED.sale_recorded_later)
    found = share(packs(missing), lambda each: each.pack.sale_at is not None)
    assert found == near(0.50)


def test_the_share_of_late_first_checks():
    # Within 7 days, a late one falls among the others. So only those after 7 days are counted.
    changed = replace(PLAIN, late_first_checks=ASSUMED.late_first_checks)
    found = share(packs(changed), lambda each: first_check(each, "buyer") > 7 * DAY)
    assert found == near(0.20 * 173 / 180)


def test_every_share_in_the_file_is_tested_here():
    shares = {each.name for each in fields(ASSUMED) if type(getattr(ASSUMED, each.name)) is float}
    tested = {name for name, _ in SHARES}
    assert shares - tested == {
        "new_device_when_checking_again",
        "sale_recorded_later",
        "late_first_checks",
    }


def test_one_more_scan_can_come_again_and_again():
    found = Counter(len(each.pack.checks) - 1 for each in packs(replace(PLAIN, another_scan=0.30)))
    assert found[1] / 10_000 == near(0.70)
    assert found[2] / 10_000 == near(0.30 * 0.70)
    assert found[3] / 10_000 == near(0.30 * 0.30 * 0.70)


def test_the_shares_of_the_attacks():
    simulated = packs(replace(PLAIN, buyers_who_check=0, copied_packs=1))
    found = Counter(each.attack for each in simulated)
    assert set(found) == set(ASSUMED.attacks)
    for attack, expected in ASSUMED.attacks.items():
        assert found[attack] / 10_000 == near(expected)


# --- Times ---


def test_the_times_stay_within_their_assumptions():
    assumed = replace(
        PLAIN,
        another_scan=0.30,
        buyers_who_check_again=1,
        family_scans=1,
        scanned_before_sale=1,
    )
    longest = Counter()
    for each in packs(assumed):
        sale = each.pack.sale_at
        checks = each.pack.checks
        assert list(checks) == sorted(checks, key=lambda check: check.at)
        assert simulate.START <= sale < simulate.START + 90 * DAY
        used = each.pack.used_at
        first = next(check.at for check in checks if check.device == "buyer")
        times = {
            "before": sale - checks[0].at,
            "first": first - sale,
            "again": checks[-1].at - used,
            "family": next(c.at for c in checks if c.device == "family of buyer") - used,
        }
        assert min(times.values()) >= timedelta(0)
        for name, time in times.items():
            longest[name] = max(longest[name] or timedelta(0), time)
    # Near the end of each range, and never past it. The second check can have several steps.
    assert 29.5 * DAY < longest["before"] <= 30 * DAY
    assert 6.9 * DAY < longest["first"] <= 7 * DAY
    assert 29.5 * DAY < longest["again"] <= 30 * DAY + HOUR
    assert 23.5 * HOUR < longest["family"] <= 24 * HOUR


def test_a_late_first_check_is_within_180_days():
    late = replace(PLAIN, late_first_checks=1)
    times = [first_check(each, "buyer") for each in packs(late)]
    assert min(times) >= timedelta(0)
    assert 179 * DAY < max(times) <= 180 * DAY
    # An even spread has its middle in the middle.
    assert 85 * DAY < sum(times, timedelta(0)) / len(times) < 95 * DAY


def test_buyers_of_copies_check_late_too():
    late = replace(only("LABEL_ONLY"), late_first_checks=1)
    longest = max(each.pack.checks[-1].at - each.pack.sale_at for each in run(late, 1))
    assert 200 * DAY < longest <= 240 * DAY + HOUR  # 60 to the sale of the copy and 180
    # So does the first user of a copied code.
    for attack, user in [("CODE_COPIED_AFTER_USE", "buyer"), ("COPY_CHECKED_FIRST", "copy 1")]:
        simulated = run(replace(only(attack), late_first_checks=1), 1)
        assert max(first_check(each, user) for each in simulated) > 170 * DAY


def test_the_steps_of_one_check_are_minutes_apart():
    gaps = [each.pack.checks[1].at - each.pack.checks[0].at for each in packs(PLAIN)]
    assert min(gaps) >= timedelta(0)
    assert 4.9 * MINUTE < max(gaps) <= 5 * MINUTE


def test_the_number_of_copies_and_the_days_over_which_they_are_sold():
    numbers, longest = Counter(), timedelta(0)
    for each in packs(only("LABEL_ONLY")):
        copies = {device for device in devices(each) if device.startswith("copy")}
        numbers[len(copies)] += 1
        longest = max(longest, each.pack.checks[-1].at - each.pack.sale_at)
    assert set(numbers) == set(range(2, 21))
    assert min(numbers.values()) > 400  # evenly would be 526
    # 60 days to the sale of a copy and 7 to its check.
    assert 64 * DAY < longest <= 67 * DAY + HOUR


# --- Honest behaviour that can look odd ---


def test_a_plain_buyer_scans_and_passes():
    for each in run(PLAIN, 1):
        assert results(each) == ["READY", "PASSED"]
        assert each.pack.used_by == "buyer"
        assert each.pack.used_at == each.pack.checks[1].at


def test_a_buyer_with_cleared_storage_reads_that_the_code_was_used():
    assumed = replace(PLAIN, buyers_who_check_again=1, new_device_when_checking_again=1)
    for each in run(assumed, 1):
        assert results(each, "buyer") == ["READY", "PASSED"]
        assert results(each, "buyer, new device") == ["READY", "ALREADY_USED"]


def test_a_family_member_scans_after_the_buyer():
    for each in run(replace(PLAIN, family_scans=1), 1):
        assert devices(each) == ["buyer", "buyer", "family of buyer"]
        assert results(each) == ["READY", "PASSED", "READY"]


def test_a_buyer_who_only_scans_does_so_again():
    assumed = replace(PLAIN, buyers_who_only_scan=1, buyers_who_check_again=1)
    for each in run(assumed, 1):
        assert results(each) == ["READY", "READY"]
        assert each.pack.used_at is None


def test_a_sale_that_is_never_recorded():
    for each in run(replace(PLAIN, sale_not_recorded=1, buyers_who_check_again=1), 1):
        assert results(each) == ["READY", "NO_SALE", "READY", "NO_SALE"]
        assert each.pack.sale_at is None
        assert each.pack.used_at is None


def test_a_sale_that_is_recorded_within_48_hours_lets_a_later_check_pass():
    assumed = replace(PLAIN, sale_not_recorded=1, sale_recorded_later=1, buyers_who_check_again=1)
    seen = Counter()
    for each in run(assumed, 1):
        first_check = each.pack.checks[1].at
        assert timedelta(0) <= each.pack.sale_at - first_check <= 48 * HOUR
        last = results(each)[-1]
        assert last == ("PASSED" if each.pack.checks[-1].at >= each.pack.sale_at else "NO_SALE")
        seen[last] += 1
    assert set(seen) == {"PASSED", "NO_SALE"}


# --- Copies: the results that design section 11 names ---


def test_a_copied_label_without_the_code():
    tries = Counter()
    for each in run(only("LABEL_ONLY"), 1):
        assert each.pack.used_by == "buyer"
        assert set(results(each, "buyer")) == {"READY", "PASSED"}
        for device in set(devices(each)) - {"buyer"}:
            scan, *entries = results(each, device)
            assert scan == "READY"
            assert set(entries) <= {"WRONG_CODE", "TRY_LATER"}
            tries[len(entries)] += 1
    assert set(tries) == {1, 2, 3}


def test_a_code_copied_from_a_used_pack():
    for each in run(only("CODE_COPIED_AFTER_USE"), 1):
        assert each.pack.used_by == "buyer"
        assert results(each)[:2] == ["READY", "PASSED"]
        copies = set(devices(each)) - {"buyer"}
        assert 2 <= len(copies) <= 20
        assert all(results(each, copy) == ["READY", "ALREADY_USED"] for copy in copies)


def test_a_copy_that_is_checked_first():
    for each in run(only("COPY_CHECKED_FIRST"), 1):
        assert each.pack.used_by == "copy 1"
        assert results(each, "copy 1") == ["READY", "PASSED"]
        others = set(devices(each)) - {"copy 1"}
        assert "buyer" in others
        assert 2 <= len(others) <= 20  # the genuine buyer and 1 to 19 more copies
        assert all(results(each, other) == ["READY", "ALREADY_USED"] for other in others)


@pytest.mark.parametrize("late", [0.5, 1])
def test_a_copy_is_checked_first_also_when_buyers_check_late(late):
    for each in run(replace(only("COPY_CHECKED_FIRST"), late_first_checks=late), 1):
        assert devices(each)[:2] == ["copy 1", "copy 1"]
        assert results(each)[:2] == ["READY", "PASSED"]
        assert "PASSED" not in results(each)[2:]


@pytest.mark.parametrize("attack", ["CODE_COPIED_AFTER_USE", "COPY_CHECKED_FIRST"])
def test_a_copied_code_was_always_used_whatever_the_other_buyers_do(attack):
    assumed = replace(only(attack), buyers_who_check=0, buyers_who_only_scan=1, sale_not_recorded=1)
    for each in run(assumed, 1):
        assert results(each) == ["READY", "PASSED"]


# --- The answers, in the order of design section 11 ---

START = datetime(2026, 1, 1)


def answers(*steps: tuple[timedelta, str, str], sale: timedelta | None = timedelta(0)) -> list[str]:
    sale_at = None if sale is None else START + sale
    pack = answered([Step(START + after, device, code) for after, device, code in steps], sale_at)
    return [check.result for check in pack.checks]


def test_stage_and_code_are_recorded_as_the_application_does():
    steps = [Step(START, "a", code) for code in ("NONE", "WRONG", "RIGHT")]
    assert [(c.stage, c.code_result, c.result) for c in answered(steps, START).checks] == [
        ("SCAN", "NONE", "READY"),
        ("REDEEM", "WRONG", "WRONG_CODE"),
        ("REDEEM", "RIGHT", "PASSED"),
    ]


def test_a_wrong_code_comes_before_a_missing_sale():
    assert answers((HOUR, "a", "WRONG"), (HOUR, "a", "RIGHT"), sale=None) == [
        "WRONG_CODE",
        "NO_SALE",
    ]


def test_a_missing_sale_uses_nothing_and_a_sale_at_that_moment_counts():
    steps = [(HOUR, "a", "RIGHT"), (2 * HOUR, "b", "RIGHT"), (3 * HOUR, "a", "RIGHT")]
    assert answers(*steps, sale=2 * HOUR) == ["NO_SALE", "PASSED", "ALREADY_USED"]


def test_ten_wrong_codes_within_an_hour_stop_every_code():
    ten = [(MINUTE * number, "a", "WRONG") for number in range(10)]
    assert answers(*ten) == ["WRONG_CODE"] * 10
    for code in ("RIGHT", "WRONG"):
        assert answers(*ten, (59 * MINUTE, "b", code))[-1] == "TRY_LATER"
    # The first of the ten is an hour old and no longer counts.
    assert answers(*ten, (60 * MINUTE, "b", "RIGHT"))[-1] == "PASSED"
    assert answers(*ten, (59 * MINUTE, "b", "NONE"))[-1] == "READY"


def test_an_entry_that_was_not_compared_is_not_counted_as_wrong():
    ten = [(MINUTE * number, "a", "WRONG") for number in range(10)]
    pack = answered(
        [Step(START + at, *rest) for at, *rest in [*ten, (HOUR / 2, "a", "RIGHT")]], START
    )
    assert (pack.checks[-1].stage, pack.checks[-1].code_result) == ("REDEEM", "NONE")
    assert pack.used_at is None


# --- The simulator itself ---


def test_the_simulator_knows_no_rule_and_no_score():
    # Otherwise the packs could be made to fit what judges them.
    tree = ast.parse(Path(simulate.__file__).read_text())
    imported = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert {name for name in imported if name.startswith("app")} == {"app.detection.checks"}
