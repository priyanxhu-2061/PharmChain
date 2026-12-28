"""The numbers that the anomaly score is worked out from. No database."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from math import log1p

import pytest

from app.detection import features
from app.detection.checks import Check, Pack

SALE = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
BUYER, OTHER = "a" * 64, "b" * 64


def after(hours: float) -> datetime:
    return SALE + timedelta(hours=hours)


PACK = Pack(
    checks=[
        Check(after(1), BUYER, "SCAN", "NONE", "READY"),
        Check(after(2), BUYER, "REDEEM", "WRONG", "WRONG_CODE"),
        Check(after(4), BUYER, "REDEEM", "RIGHT", "PASSED"),
        Check(after(10), OTHER, "SCAN", "NONE", "READY"),
        Check(after(11), OTHER, "REDEEM", "RIGHT", "ALREADY_USED"),
        Check(after(19), BUYER, "SCAN", "NONE", "READY"),
    ],
    sale_at=SALE,
    used_at=after(4),
    used_by=BUYER,
)
DAYS_90 = 2160


def of(pack: Pack, now: datetime) -> dict[str, float]:
    return dict(zip(features.NAMES, features.of(pack, now), strict=True))


def test_the_names_and_their_order():
    # A trained model depends on both.
    assert features.NAMES == (
        "scans",
        "median_gap",
        "shortest_gap",
        "wrong_codes",
        "devices",
        "scans_after_use",
        "hours_since_sale",
        "no_sale",
    )


def test_a_pack_worked_out_by_hand():
    # The gaps are 1, 2, 6, 1 and 8 hours.
    assert of(PACK, after(24)) == pytest.approx(
        {
            "scans": log1p(6),
            "median_gap": log1p(2),
            "shortest_gap": log1p(1),
            "wrong_codes": log1p(1),
            "devices": log1p(2),
            "scans_after_use": log1p(1),
            "hours_since_sale": log1p(24),
            "no_sale": 0,
        }
    )


def test_a_later_check_does_not_change_an_earlier_moment():
    # The gaps are 1 and 2 hours, and the median is between them.
    expected = {
        "scans": log1p(3),
        "median_gap": log1p(1.5),
        "shortest_gap": log1p(1),
        "wrong_codes": log1p(1),
        "devices": log1p(1),
        "scans_after_use": 0,
        "hours_since_sale": log1p(5),
        "no_sale": 0,
    }
    assert of(PACK, after(5)) == pytest.approx(expected)
    assert of(replace(PACK, checks=PACK.checks[:3]), after(5)) == pytest.approx(expected)


def test_a_check_at_this_moment_counts():
    assert of(PACK, after(4))["scans"] == log1p(3)


def test_the_order_of_the_checks_does_not_matter():
    turned = replace(PACK, checks=PACK.checks[::-1])
    assert features.of(turned, after(24)) == features.of(PACK, after(24))


@pytest.mark.parametrize("count", [0, 1])
def test_without_two_checks_both_gaps_are_90_days(count):
    values = of(replace(PACK, checks=PACK.checks[:count]), after(24))
    assert values["scans"] == log1p(count)
    assert values["median_gap"] == values["shortest_gap"] == log1p(DAYS_90)


@pytest.mark.parametrize("sale_at", [None, after(6)])
def test_without_a_sale_up_to_now(sale_at):
    values = of(replace(PACK, sale_at=sale_at), after(5))
    assert values["hours_since_sale"] == 0
    assert values["no_sale"] == 1


def test_a_sale_at_this_moment_counts():
    values = of(PACK, SALE)
    assert values["hours_since_sale"] == 0
    assert values["no_sale"] == 0


def test_scans_after_a_use_by_an_unknown_device_are_not_counted():
    assert of(replace(PACK, used_by=None), after(24))["scans_after_use"] == 0


def test_every_value_is_a_float():
    for pack in (PACK, Pack([], None, None, None)):
        assert {type(value) for value in features.of(pack, after(24))} == {float}
