"""The figures, against examples that were counted by hand. Every pack here is made up."""

from dataclasses import replace
from datetime import timedelta
from math import inf, sqrt

import pytest

import measures
import replay
import simulate
from measures import Counts, Listed, Values, difference, figures, spread, tally, warned
from replay import SCORE, SEVERITY, Peaks, ScoreLimit

SYSTEMS = replay.load().systems
MODEL = "a made-up model"
VALUES = Values(wrong_codes=3, devices=4, scans=6, score_limit=ScoreLimit(0.6, MODEL))
START, DAY = simulate.START, timedelta(days=1)
LABEL, USED, FIRST = (
    simulate.LABEL_ONLY,
    simulate.CODE_COPIED_AFTER_USE,
    simulate.COPY_CHECKED_FIRST,
)


def pack(attack=None, copies=(), checked=True, sees_codes=True, **reached) -> Peaks:
    """`reached` gives (day, value) for each change of a rule, and `copies` the days of their
    checks."""
    changes = {
        rule: tuple((START + day * DAY, value) for day, value in reached.get(rule, ()))
        for rule in SEVERITY
    }
    return Peaks(
        model=MODEL,
        sees_codes=sees_codes,
        copied=attack is not None,
        attack=attack,
        checked=checked,
        copy_checks=tuple(START + day * DAY for day in copies),
        changes=changes,
        highest={
            rule: max((value for _, value in each), default=0) for rule, each in changes.items()
        },
    )


def all_warned(packs, system="E", values=VALUES, least="LOW"):
    return [warned(each, SYSTEMS[system], values, least) for each in packs]


def measured(packs, system="E", **more):
    return figures(packs, all_warned(packs, system, **more))


# --- One warning ---


def test_a_warning_has_its_time_its_severity_and_its_rules():
    each = pack(
        R3=[(1, 1), (2, 3), (4, 4), (5, 2)], R1=[(3, 1)], SCORE=[(1, 0.5), (4, 0.7), (6, 0.4)]
    )
    warning = warned(each, SYSTEMS["E"], VALUES)
    assert (warning.at, warning.severity) == (START + 2 * DAY, "HIGH")
    first = {rule: raised.changes[0] - START for rule, raised in warning.rules.items()}
    assert first == {"R1": 3 * DAY, "R3": 2 * DAY, SCORE: 4 * DAY}
    assert warning.rules["R3"].value == 4 and warning.rules[SCORE].value is None
    # The latest score, though it is below the limit by then.
    assert (warning.score, warning.last_change) == (0.4, START + 4 * DAY)


def test_a_limit_is_reached_by_a_count_and_passed_by_a_score():
    # As in the application: "at least 4 devices", but a score "above" its limit.
    assert warned(pack(R4=[(1, 4)]), SYSTEMS["E"], VALUES)
    assert warned(pack(R4=[(1, 3)]), SYSTEMS["E"], VALUES) is None
    assert warned(pack(SCORE=[(1, 0.6)]), SYSTEMS["E"], VALUES) is None
    assert warned(pack(SCORE=[(1, 0.61)]), SYSTEMS["E"], VALUES)


def test_a_system_warns_with_its_own_rules_only():
    code, score = pack(R1=[(1, 1)]), pack(SCORE=[(1, 0.9)])
    assert [warned(code, SYSTEMS[name], VALUES) is not None for name in "DE"] == [True, True]
    assert [warned(score, SYSTEMS[name], VALUES) is not None for name in "DE"] == [False, True]
    assert warned(pack(R4=[(1, 9)]), SYSTEMS["D"], VALUES).score is None
    blind = pack(sees_codes=False, R4=[(1, 9)], SCORE=[(1, 0.9)])
    assert [bool(warned(blind, SYSTEMS[name], VALUES)) for name in "ABC"] == [False, True, True]


def test_a_pack_that_was_seen_in_another_way_is_refused():
    with pytest.raises(ValueError, match="another way"):
        warned(pack(), SYSTEMS["B"], VALUES)
    with pytest.raises(ValueError, match="another way"):
        tally([pack(sees_codes=False)], SYSTEMS["E"], VALUES)


def test_a_percentile_is_no_limit_of_a_score():
    with pytest.raises(ValueError, match="percentile"):
        ScoreLimit(99, MODEL)
    with pytest.raises(ValueError, match="no limit"):
        warned(pack(), SYSTEMS["E"], replace(VALUES, score_limit=None))
    assert warned(pack(), SYSTEMS["D"], replace(VALUES, score_limit=None)) is None


def test_a_limit_of_another_model_is_refused():
    other = replace(VALUES, score_limit=ScoreLimit(0.6, "another"))
    with pytest.raises(ValueError, match="another model"):
        warned(pack(), SYSTEMS["E"], other)
    with pytest.raises(ValueError, match="another model"):
        tally([pack()], SYSTEMS["E"], other)


def test_warnings_of_at_least_a_severity():
    each = pack(R5=[(1, 6)], R4=[(2, 4)], R2=[(3, 1)])
    for least, day, rules in (
        ("LOW", 1, {"R2", "R4", "R5"}),
        ("MEDIUM", 2, {"R2", "R4"}),
        ("HIGH", 3, {"R2"}),
    ):
        warning = warned(each, SYSTEMS["E"], VALUES, least)
        assert (warning.at, set(warning.rules)) == (START + day * DAY, rules)
    assert warned(pack(R5=[(1, 6)]), SYSTEMS["E"], VALUES, "MEDIUM") is None


# --- Counts and shares ---

# Copied: two found, one missed although a copy was checked, one of which nobody checked a copy.
# Honest: one warned about, two not, and one that nobody checked.
EXAMPLE = [
    pack(LABEL, copies=[2, 3], R3=[(3, 3)]),
    pack(USED, copies=[5], R1=[(5, 1)], R6=[(5, 1)]),
    pack(USED, copies=[5], R4=[(5, 2)]),
    pack(LABEL),
    pack(R6=[(1, 1)]),
    pack(R4=[(1, 1)]),
    pack(R4=[(1, 2)]),
    pack(checked=False),
]


def test_counts_and_shares_of_an_example():
    found = measured(EXAMPLE)
    assert found.counts == Counts(tp=2, fp=1, tn=3, fn=2)
    assert found.counts.precision == pytest.approx(2 / 3)
    assert found.counts.recall == pytest.approx(2 / 4)
    assert found.counts.f1 == pytest.approx(4 / 7)
    assert found.counts.false_alarm_rate == pytest.approx(1 / 4)
    assert found.recall_by_attack == {LABEL: 1 / 2, USED: 1 / 2, FIRST: None}
    assert found.recall_if_a_copy_was_checked == pytest.approx(2 / 3)
    assert found.false_alarm_rate_if_checked == pytest.approx(1 / 3)
    # Copied and honest packs, by rule. One pack can have several.
    nothing = (0, 0)
    assert found.packs_by_rule == {
        "R1": (1, 0), "R2": nothing, "R3": (1, 0), "R4": nothing, "R5": nothing, "R6": (1, 1),
        SCORE: nothing,
    }  # fmt: skip


@pytest.mark.parametrize("system", "ABCDE")
@pytest.mark.parametrize("least", ["LOW", "MEDIUM", "HIGH"])
def test_the_quick_count_is_the_same(system, least):
    sees = SYSTEMS[system].sees_codes
    packs = [replace(each, sees_codes=sees) for each in EXAMPLE]
    counts = tally(packs, SYSTEMS[system], VALUES, least)
    assert counts == measured(packs, system, least=least).counts


def test_without_any_warning():
    found = measured([pack(LABEL, copies=[1]), pack()])
    assert found.counts == Counts(tp=0, fp=0, tn=1, fn=1)
    # Nobody was warned about, so there is no share of right warnings: neither 0 nor 1.
    assert found.counts.precision is None
    assert (found.counts.recall, found.counts.f1, found.counts.false_alarm_rate) == (0, 0, 0)
    assert (found.days, found.checks_of_copies, found.followed) == (None, None, 0)
    assert found.by_luck == 0
    empty = {10: Listed(0, 0), 20: Listed(0, 0), 50: Listed(0, 0)}
    assert found.first_in_list == found.first_in_list_without_score == empty


def test_without_copied_packs():
    found = measured([pack(R1=[(1, 1)]), pack()])
    assert found.counts == Counts(tp=0, fp=1, tn=1, fn=0)
    assert (found.counts.precision, found.counts.recall) == (0, None)
    assert found.recall_if_a_copy_was_checked is None
    assert set(found.recall_by_attack.values()) == {None}
    # Without a copied pack and without a warning there is nothing to find or to get wrong.
    assert measured([pack()]).counts.f1 is None


def test_without_checked_packs():
    found = measured([pack(LABEL, checked=False), pack(checked=False)])
    assert found.false_alarm_rate_if_checked is None
    assert found.recall_if_a_copy_was_checked is None
    assert found.counts.false_alarm_rate == 0


def test_without_packs():
    found = measured([])
    counts = found.counts
    assert (counts.precision, counts.recall, counts.f1, counts.false_alarm_rate) == (None,) * 4


# --- When ---


def test_time_and_checks_from_the_first_check_of_a_copy():
    found = measured(
        [
            pack(LABEL, copies=[2, 3, 7], R4=[(5, 4)]),  # 3 days and 2 checks
            pack(LABEL, copies=[2], R1=[(2, 1)]),  # at once, at that very check
            pack(LABEL, copies=[2]),  # never
            pack(R1=[(1, 1)]),  # honest
        ]
    )
    assert (found.days, found.checks_of_copies, found.followed) == (1.5, 1.5, 2)


def test_a_warning_before_the_first_check_of_a_copy_is_luck():
    early = pack(LABEL, copies=[4, 6], R2=[(1, 1)], R4=[(2, 4), (6, 5)])
    warning = warned(early, SYSTEMS["E"], VALUES)
    assert measures.early_rules(early, warning) == ("R2", "R4")
    found = measured([early])
    # It counts as found all the same. The next sign from the copies on was new evidence of R4.
    assert (found.counts.tp, found.by_luck) == (1, 1)
    assert (found.days, found.checks_of_copies) == (2, 2)
    # Also if nobody ever checked a copy, and then there is no time to give.
    never = pack(LABEL, R2=[(1, 1)])
    assert measures.early_rules(never, warned(never, SYSTEMS["E"], VALUES)) == ("R2",)
    assert (measured([never]).by_luck, measured([never]).days) == (1, None)
    # At the very check is no luck.
    at_once = pack(LABEL, copies=[4], R1=[(4, 1)])
    assert measured([at_once]).by_luck == 0
    # An honest pack is never warned about by luck.
    assert measured([pack(R2=[(1, 1)])]).by_luck == 0


# --- The list of the regulator ---


def test_the_list_is_in_the_order_of_the_application():
    packs = [
        pack(R6=[(9, 1)], SCORE=[(1, 0.9)]),  # LOW: last, though it is the most unusual
        pack(R1=[(1, 1)], SCORE=[(1, 0.5)]),
        pack(LABEL, R1=[(3, 1)], SCORE=[(1, 0.4)]),
        pack(LABEL, R1=[(2, 1)], SCORE=[(1, 0.5)]),
        pack(SCORE=[(1, 0.2)]),  # not in it
    ]
    warnings = all_warned(packs)
    assert measures.regulators_list(warnings) == [3, 1, 2, 0]
    assert measures.regulators_list(warnings, by_score=False) == [2, 3, 1, 0]


def test_the_time_in_the_list_is_that_of_the_last_new_evidence():
    # The first pack was checked again on day 8, but its evidence stayed the same.
    packs = [pack(R4=[(1, 4)], R3=[(8, 1)]), pack(R4=[(1, 4), (5, 5)])]
    assert measures.regulators_list(all_warned(packs)) == [1, 0]


def test_equal_packs_stay_in_their_order():
    assert measures.regulators_list(all_warned([pack(R1=[(1, 1)])] * 3)) == [0, 1, 2]


def test_how_many_of_the_first_packs_are_copied():
    packs = [pack(LABEL, R1=[(day, 1)]) for day in range(12)]
    packs += [pack(R1=[(day, 1)]) for day in range(20, 24)]
    first = measured(packs).first_in_list
    # 4 honest packs are on top. Only 16 are in the list.
    assert first == {10: Listed(6, 10), 20: Listed(12, 16), 50: Listed(12, 16)}


# --- Over several runs ---


def test_the_spread_of_an_example():
    found = spread([2, 4, None, 4, 6])
    assert (found.mean, found.smallest, found.largest, found.runs) == (4, 2, 6, 4)
    assert found.deviation == pytest.approx(sqrt(8 / 3))  # of a sample: n - 1


def test_the_spread_of_one_value_and_of_none():
    assert spread([0.5]) == measures.Spread(0.5, None, 0.5, 0.5, 1)
    assert spread([None, None]) == spread([]) == measures.Spread(None, None, None, None, 0)
    assert spread([0, 0]).mean == 0


def test_the_interval_of_a_worked_example():
    # Differences 1, 2, 3, 4, 5: mean 3, standard deviation sqrt(2.5), and Student's t for 4 degrees
    # of freedom is 2.776 (printed tables). 2.776 * sqrt(2.5 / 5) = 1.963.
    found = difference([11, 12, 13, 14, 15], [10, 10, 10, 10, 10])
    assert (found.mean, found.runs) == (3, 5)
    assert found.low == pytest.approx(3 - 1.963, abs=0.001)
    assert found.high == pytest.approx(3 + 1.963, abs=0.001)
    assert found.above_zero


def test_the_interval_of_thirty_runs_uses_29_degrees_of_freedom():
    found = difference([1, -1] * 15, [0] * 30)
    # Printed tables: 2.045. The deviation is sqrt(30 / 29).
    assert found.high == pytest.approx(2.045 * sqrt(30 / 29) / sqrt(30), abs=0.0005)
    assert not found.above_zero


def test_a_difference_is_above_zero_only_if_all_of_the_interval_is():
    assert not difference([1, 1, 1], [1, 1, 1]).above_zero
    assert difference([2, 2, 2], [1, 1, 1]).above_zero
    assert not difference([1, 1, 1], [2, 2, 2]).above_zero
    assert not difference([1], [0]).above_zero  # one run has no interval


def test_only_runs_with_both_values_are_compared():
    found = difference([5, None, 3, 4], [1, 1, None, 2])
    assert (found.mean, found.runs) == (3, 2)
    none = difference([None], [1])
    assert (none.mean, none.low, none.high, none.runs) == (None, None, None, 0)
    with pytest.raises(ValueError):
        difference([1, 2], [1])


def test_no_figure_is_infinite():
    for each in (spread([1, 2]), difference([1, 2], [0, 0])):
        assert all(abs(value) < inf for value in vars(each).values())
