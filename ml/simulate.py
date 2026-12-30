"""Simulated packs: honest buyers, and packs of which copies are sold.

First it is drawn who does what and when, as assumptions.toml says. Then every step gets the answer
that the application would give. No rule and no score is used here: they are judged on these packs.
"""

import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, fields
from datetime import UTC, datetime, timedelta
from math import isclose
from pathlib import Path
from random import Random

from app.detection.checks import Check, Pack

FILE = Path(__file__).with_name("assumptions.toml")
# Any date will do, because only the times between the checks matter.
START = datetime(2026, 1, 1, tzinfo=UTC)

LABEL_ONLY = "LABEL_ONLY"
CODE_COPIED_AFTER_USE = "CODE_COPIED_AFTER_USE"
COPY_CHECKED_FIRST = "COPY_CHECKED_FIRST"

# As in the application (backend/app/services/redemption.py), which imports the database.
MOST_WRONG = 10
WRONG_WITHIN = timedelta(hours=1)


@dataclass(frozen=True)
class Assumptions:
    """The numbers of assumptions.toml, which explains each of them. Every float is a share."""

    packs: int
    days: int
    copied_packs: float
    buyers_who_check: float
    buyers_who_only_scan: float
    another_scan: float
    typing_mistake: float
    buyers_who_check_again: float
    check_again_within_days: int
    new_device_when_checking_again: float
    family_scans: float
    sale_not_recorded: float
    sale_recorded_later: float
    sale_recorded_within_hours: int
    scanned_before_sale: float
    fewest_copies: int
    most_copies: int
    copies_spread_over_days: int
    fewest_tries_of_a_wrong_code: int
    most_tries_of_a_wrong_code: int
    first_check_within_days: int
    late_first_checks: float
    late_first_check_within_days: int
    minutes_between_steps: int
    family_scan_within_hours: int
    scan_before_sale_within_days: int
    attacks: dict[str, float]


@dataclass(frozen=True)
class Simulated:
    pack: Pack
    copied: bool
    attack: str | None


@dataclass(frozen=True)
class Step:
    """One scan of a label, or one entry of a code."""

    at: datetime
    device: str
    # NONE is a scan. RIGHT or WRONG is a code that is entered.
    code: str


def load(path: Path = FILE) -> Assumptions:
    # A missing or unknown name is a TypeError.
    return checked(Assumptions(**tomllib.loads(path.read_text())["simulation"]))


def checked(assumed: Assumptions) -> Assumptions:
    """The same numbers. A ValueError if they cannot be."""
    if set(assumed.attacks) != {LABEL_ONLY, CODE_COPIED_AFTER_USE, COPY_CHECKED_FIRST}:
        raise ValueError(f"unknown or missing attacks: {sorted(assumed.attacks)}")
    shares = {
        each.name: getattr(assumed, each.name) for each in fields(assumed) if each.type is float
    }
    for name, share in (shares | assumed.attacks).items():
        if not 0 <= share <= 1:
            raise ValueError(f"{name} is no share from 0 to 1: {share}")
    if not isclose(sum(assumed.attacks.values()), 1):
        raise ValueError("the shares of the attacks do not add up to 1")
    return assumed


def seeds(purpose: str) -> range:
    """The seeds for "training", "tuning" or "test"."""
    first, last = tomllib.loads(FILE.read_text())["seeds"][purpose]
    return range(first, last + 1)


def run(assumed: Assumptions, seed: int) -> list[Simulated]:
    """All packs of one run, also those that nobody checks."""
    rng = Random(seed)
    return [one_pack(rng, assumed) for _ in range(assumed.packs)]


def one_pack(rng: Random, assumed: Assumptions) -> Simulated:
    sold_at = START + evenly(rng, days=assumed.days)
    attack = None
    if chance(rng, assumed.copied_packs):
        [attack] = rng.choices(list(assumed.attacks), list(assumed.attacks.values()))

    steps = scan_before_sale(rng, assumed, sold_at)
    if attack in (CODE_COPIED_AFTER_USE, COPY_CHECKED_FIRST):
        first_user = "buyer" if attack == CODE_COPIED_AFTER_USE else "copy 1"
        used_at, checks = buyer(rng, assumed, sold_at, first_user, uses_code=True)
        steps += checks
        if attack == COPY_CHECKED_FIRST:
            steps += buyer(rng, assumed, used_at, "buyer")[1]
        steps += copies(rng, assumed, attack, used_at)
        sale_at = sold_at  # without a recorded sale, the code could not be used
    else:
        checked_at, checks = buyer(rng, assumed, sold_at, "buyer")
        steps += checks
        if attack == LABEL_ONLY:
            steps += copies(rng, assumed, attack, sold_at)
        sale_at = recorded_sale(rng, assumed, sold_at, checked_at)
    return Simulated(answered(steps, sale_at), attack is not None, attack)


# --- Who does what, and when ---


def chance(rng: Random, share: float) -> bool:
    return rng.random() < share


def evenly(rng: Random, **longest: float) -> timedelta:
    """A time from 0 to the longest, such as days=7, all equally likely."""
    return timedelta(**longest) * rng.random()


def scan_before_sale(rng: Random, assumed: Assumptions, sold_at: datetime) -> list[Step]:
    if not chance(rng, assumed.scanned_before_sale):
        return []
    before = evenly(rng, days=assumed.scan_before_sale_within_days)
    return [Step(sold_at - before, "somebody before the sale", "NONE")]


def recorded_sale(
    rng: Random, assumed: Assumptions, sold_at: datetime, checked_at: datetime
) -> datetime | None:
    """When the sale was recorded: at once, only after the buyer's first check, or never."""
    if not chance(rng, assumed.sale_not_recorded):
        return sold_at
    if not chance(rng, assumed.sale_recorded_later):
        return None
    return checked_at + evenly(rng, hours=assumed.sale_recorded_within_hours)


def buyer(
    rng: Random,
    assumed: Assumptions,
    sold_at: datetime,
    name: str,
    printed: str = "RIGHT",
    uses_code: bool = False,
) -> tuple[datetime, list[Step]]:
    """When the buyer's first check ended, and every step of the buyer and the family. `printed` is
    the code on the pack. `uses_code`: this buyer surely checks and enters it."""
    late = chance(rng, assumed.late_first_checks)
    within = assumed.late_first_check_within_days if late else assumed.first_check_within_days
    begins = sold_at + evenly(rng, days=within)
    if not uses_code and not chance(rng, assumed.buyers_who_check):
        return begins, []
    if not uses_code and chance(rng, assumed.buyers_who_only_scan):
        printed = "NONE"  # never entered

    steps = one_check(rng, assumed, begins, name, printed)
    ended = steps[-1].at
    if chance(rng, assumed.buyers_who_check_again):
        again = ended + evenly(rng, days=assumed.check_again_within_days)
        new = chance(rng, assumed.new_device_when_checking_again)
        device = f"{name}, new device" if new else name
        steps += one_check(rng, assumed, again, device, printed)
    if chance(rng, assumed.family_scans):
        later = ended + evenly(rng, hours=assumed.family_scan_within_hours)
        steps.append(Step(later, f"family of {name}", "NONE"))
    return ended, steps


def one_check(
    rng: Random, assumed: Assumptions, begins: datetime, device: str, printed: str
) -> list[Step]:
    """One or more scans, then the code until the buyer is done with it."""
    codes = ["NONE"]
    while chance(rng, assumed.another_scan):
        codes.append("NONE")
    if printed == "RIGHT":
        while chance(rng, assumed.typing_mistake):
            codes.append("WRONG")
        codes.append("RIGHT")
    elif printed == "WRONG":
        # A typing mistake would change nothing: the code is wrong either way.
        fewest, most = assumed.fewest_tries_of_a_wrong_code, assumed.most_tries_of_a_wrong_code
        codes += ["WRONG"] * rng.randint(fewest, most)

    steps, at = [], begins
    for code in codes:
        steps.append(Step(at, device, code))
        at += evenly(rng, minutes=assumed.minutes_between_steps)
    return steps


def copies(rng: Random, assumed: Assumptions, attack: str, begins: datetime) -> list[Step]:
    """Every step of the buyers of the copies. Not of copy 1 in COPY_CHECKED_FIRST: it was used
    before the others are sold."""
    number = rng.randint(assumed.fewest_copies, assumed.most_copies)
    first = 2 if attack == COPY_CHECKED_FIRST else 1
    printed = "WRONG" if attack == LABEL_ONLY else "RIGHT"
    steps = []
    for copy in range(first, number + 1):
        sold_at = begins + evenly(rng, days=assumed.copies_spread_over_days)
        steps += buyer(rng, assumed, sold_at, f"copy {copy}", printed)[1]
    return steps


# --- What the application answers ---


def answered(steps: Iterable[Step], sale_at: datetime | None) -> Pack:
    """The checks as scan_records would hold them. The original and all its copies are one unit for
    the ledger: they have one sale, one use and one count of wrong codes."""
    checks: list[Check] = []
    used_at = used_by = None
    for step in sorted(steps, key=lambda step: step.at):
        sold = sale_at is not None and sale_at <= step.at
        code_result, result = answer(step, sold, used_by, checks)
        if result == "PASSED":
            used_at, used_by = step.at, step.device
        stage = "SCAN" if step.code == "NONE" else "REDEEM"
        checks.append(Check(step.at, step.device, stage, code_result, result))
    return Pack(checks, sale_at, used_at, used_by)


def answer(step: Step, sold: bool, used_by: str | None, earlier: list[Check]) -> tuple[str, str]:
    """What becomes of the code, and the result, in the order of design section 11. Results that
    have nothing to do with buyers or copies, such as a recall, are not simulated."""
    if step.code == "NONE":
        return "NONE", "READY"
    if too_many_wrong(step.at, earlier):
        return "NONE", "TRY_LATER"  # the code is not even compared
    if step.code == "WRONG":
        return "WRONG", "WRONG_CODE"
    if not sold:
        return "RIGHT", "NO_SALE"
    if used_by is None:
        return "RIGHT", "PASSED"
    return "RIGHT", "ALREADY_CHECKED" if used_by == step.device else "ALREADY_USED"


def too_many_wrong(now: datetime, earlier: list[Check]) -> bool:
    wrong = [each for each in earlier if each.code_result == "WRONG"]
    return sum(each.at > now - WRONG_WITHIN for each in wrong) >= MOST_WRONG
