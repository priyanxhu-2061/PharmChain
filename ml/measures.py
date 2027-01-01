"""From what replay.py kept to figures: which packs a system warns about, how many of them are
copied, how soon, and how much this differs from run to run. All of it is about simulated packs.

A figure whose denominator is 0 is None, never 0 or 1: nothing was measured then.
"""

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import inf, sqrt
from statistics import fmean, stdev

from scipy.stats import t as student

import simulate
from replay import SCORE, SEVERITY, Peaks, ScoreLimit, System

# As in services/alerts.py, the highest first.
SEVERITIES = ("HIGH", "MEDIUM", "LOW")
ATTACKS = (simulate.LABEL_ONLY, simulate.CODE_COPIED_AFTER_USE, simulate.COPY_CHECKED_FIRST)
FIRST_PACKS = (10, 20, 50)
CONFIDENCE = 0.95


# --- One pack ---


@dataclass(frozen=True)
class Values:
    """The limits that can be chosen. R1, R2 and R6 always need one check."""

    wrong_codes: int
    devices: int
    scans: int
    # From train.limits() or Model.limit. None for a system without a score.
    score_limit: ScoreLimit | None = None


@dataclass(frozen=True)
class Raised:
    """One open alert, as the application would hold it."""

    # When it was raised, and each time that its evidence was new (R11 in the design). The last
    # one is last_seen_at.
    changes: tuple[datetime, ...]
    # The latest evidence. None for SCORE, which has none.
    value: float | None


@dataclass(frozen=True)
class Warning:
    """What a system has raised about one pack by the end of the run."""

    # The first moment, and the highest severity.
    at: datetime
    severity: str
    rules: dict[str, Raised]
    # The latest one, also if it is below the limit by then. None for a system without a score.
    score: float | None
    last_change: datetime


def warned(peaks: Peaks, system: System, values: Values, least: str = "LOW") -> Warning | None:
    """None if the system never warned about this pack. `least`: only rules of this severity or a
    higher one count."""
    check_match(peaks, system, values)
    rules = {
        rule: raised(rule, peaks.changes[rule], limit)
        for rule, limit in limits(system, values, least).items()
        if reaches(rule, peaks.highest[rule], limit)
    }
    if not rules:
        return None
    return Warning(
        at=min(each.changes[0] for each in rules.values()),
        severity=min((SEVERITY[rule] for rule in rules), key=SEVERITIES.index),
        rules=rules,
        score=peaks.changes[SCORE][-1][1]
        if SCORE in system.rules and peaks.changes[SCORE]
        else None,
        last_change=max(each.changes[-1] for each in rules.values()),
    )


def check_match(peaks: Peaks, system: System, values: Values) -> None:
    """The one place where system, model and limit are compared. A wrong mix would give figures that
    look right."""
    if peaks.sees_codes != system.sees_codes:
        raise ValueError(f"the pack was replayed in another way than {system.title} sees it")
    if values.score_limit is not None and values.score_limit.model != peaks.model:
        raise ValueError(f"the limit of the score for {system.title} is that of another model")


def limits(system: System, values: Values, least: str) -> dict[str, float]:
    """For each rule of the system that counts."""
    if SCORE in system.rules and values.score_limit is None:
        raise ValueError(f"no limit of the score for {system.title}")
    every = {
        "R1": 1,
        "R2": 1,
        "R3": values.wrong_codes,
        "R4": values.devices,
        "R5": values.scans,
        "R6": 1,
        SCORE: values.score_limit.score if values.score_limit else None,
    }
    counts = SEVERITIES[: SEVERITIES.index(least) + 1]
    return {rule: every[rule] for rule in system.rules if SEVERITY[rule] in counts}


def reaches(rule: str, value: float, limit: float) -> bool:
    # As in the application: "at least" so many, but a score "above" its limit.
    return value > limit if rule == SCORE else value >= limit


def raised(rule: str, changes: Sequence[tuple[datetime, float]], limit: float) -> Raised:
    """As raise_alerts() in the application: evidence that is the same as before changes nothing,
    also if the rule did not apply for a time in between."""
    times: list[datetime] = []
    evidence = None
    for at, value in changes:
        # A score is no evidence, so it is new only once.
        new = not times if rule == SCORE else value != evidence
        if new and reaches(rule, value, limit):
            times.append(at)
            evidence = None if rule == SCORE else value
    return Raised(tuple(times), evidence)


def early_rules(peaks: Peaks, warning: Warning) -> tuple[str, ...]:
    """The rules that warned about a copied pack before any copy of it was checked. They were right
    by luck. Empty for an honest pack."""
    if not peaks.copied:
        return ()
    return tuple(
        rule
        for rule, each in warning.rules.items()
        if not peaks.copy_checks or each.changes[0] < peaks.copy_checks[0]
    )


def delay(peaks: Peaks, warning: Warning) -> tuple[float, int] | None:
    """Days, and checks of copies, from the first check of a copy to the first warning from then on:
    an alert that is raised, or new evidence for an open one. The check that led to it is counted,
    so 1 is the least. None if no copy was checked or nothing came after it."""
    if not peaks.copy_checks:
        return None
    first = peaks.copy_checks[0]
    later = [at for each in warning.rules.values() for at in each.changes if at >= first]
    if not later:
        return None
    return (min(later) - first) / timedelta(days=1), bisect_right(peaks.copy_checks, min(later))


# --- One run ---


@dataclass(frozen=True)
class Counts:
    tp: int
    fp: int
    tn: int
    fn: int

    @property
    def precision(self) -> float | None:
        return share(self.tp, self.tp + self.fp)

    @property
    def recall(self) -> float | None:
        return share(self.tp, self.tp + self.fn)

    @property
    def f1(self) -> float | None:
        """From the counts, so it is 0 and not None if a system never warns although there are
        copied packs. None only if there is neither a copied pack nor a warning."""
        return share(2 * self.tp, 2 * self.tp + self.fp + self.fn)

    @property
    def false_alarm_rate(self) -> float | None:
        return share(self.fp, self.fp + self.tn)


@dataclass(frozen=True)
class Listed:
    """The top of the regulator's list, which can be shorter than what was asked for."""

    copied: int
    packs: int


@dataclass(frozen=True)
class Figures:
    counts: Counts
    # None for an attack that is not in the run.
    recall_by_attack: dict[str, float | None]
    recall_if_a_copy_was_checked: float | None
    false_alarm_rate_if_checked: float | None
    # Copied and honest packs that each rule warned about. Also has the rules that this system does
    # not have, with 0.
    packs_by_rule: dict[str, tuple[int, int]]
    # Copied packs with a warning before any copy had been checked. They are in `counts` too.
    by_luck: int
    # The means of delay() over the packs that have one, and how many these are.
    days: float | None
    checks_of_copies: float | None
    followed: int
    # As the application orders it, and by severity and time only.
    first_in_list: dict[int, Listed]
    first_in_list_without_score: dict[int, Listed]


def tally(packs: Sequence[Peaks], system: System, values: Values, least: str = "LOW") -> Counts:
    """The same counts as figures(), but much faster, for trying many values."""
    needed = limits(system, values, least).items()
    counted = {(copied, found): 0 for copied in (True, False) for found in (True, False)}
    for peaks in packs:
        check_match(peaks, system, values)
        highest = peaks.highest
        found = any(reaches(rule, highest[rule], limit) for rule, limit in needed)
        counted[peaks.copied, found] += 1
    return Counts(
        tp=counted[True, True],
        fp=counted[False, True],
        tn=counted[False, False],
        fn=counted[True, False],
    )


def figures(packs: Sequence[Peaks], warnings: Sequence[Warning | None]) -> Figures:
    """For all packs of one run, also those that nobody checked. The warnings are those of one
    system, in the same order."""
    both = list(zip(packs, warnings, strict=True))
    copied = [(peaks, warning) for peaks, warning in both if peaks.copied]
    honest = [(peaks, warning) for peaks, warning in both if not peaks.copied]
    found = [(peaks, warning) for peaks, warning in copied if warning]
    alarms = [warning for _, warning in honest if warning]
    delays = [each for peaks, warning in found if (each := delay(peaks, warning))]
    return Figures(
        counts=Counts(len(found), len(alarms), len(honest) - len(alarms), len(copied) - len(found)),
        recall_by_attack={
            attack: share_warned([w for peaks, w in copied if peaks.attack == attack])
            for attack in ATTACKS
        },
        recall_if_a_copy_was_checked=share_warned([w for peaks, w in copied if peaks.copy_checks]),
        false_alarm_rate_if_checked=share_warned([w for peaks, w in honest if peaks.checked]),
        packs_by_rule={
            rule: (
                sum(rule in warning.rules for _, warning in found),
                sum(rule in warning.rules for warning in alarms),
            )
            for rule in SEVERITY
        },
        by_luck=sum(bool(early_rules(peaks, warning)) for peaks, warning in found),
        days=fmean(days for days, _ in delays) if delays else None,
        checks_of_copies=fmean(checks for _, checks in delays) if delays else None,
        followed=len(delays),
        first_in_list=first_in_list(packs, regulators_list(warnings)),
        first_in_list_without_score=first_in_list(packs, regulators_list(warnings, by_score=False)),
    )


def share(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def share_warned(warnings: Sequence[Warning | None]) -> float | None:
    return share(sum(warning is not None for warning in warnings), len(warnings))


def regulators_list(warnings: Sequence[Warning | None], by_score: bool = True) -> list[int]:
    """The places of the packs in the run, in the order of list_packs() in the application: by
    severity, score and last new evidence. Packs that are equal in all of it stay in the order of
    the run, where the application takes their random codes."""

    def urgency(place: int) -> tuple:
        warning = warnings[place]
        score = warning.score if by_score else None
        return (
            SEVERITIES.index(warning.severity),
            inf if score is None else -score,
            simulate.START - warning.last_change,
        )

    return sorted((place for place, each in enumerate(warnings) if each), key=urgency)


def first_in_list(packs: Sequence[Peaks], order: Sequence[int]) -> dict[int, Listed]:
    return {
        number: Listed(sum(packs[place].copied for place in order[:number]), len(order[:number]))
        for number in FIRST_PACKS
    }


# --- Several runs ---


@dataclass(frozen=True)
class Spread:
    mean: float | None
    # Of a sample, so None for fewer than two runs.
    deviation: float | None
    smallest: float | None
    largest: float | None
    # Those that have a value.
    runs: int


def spread(values: Sequence[float | None]) -> Spread:
    """One value for each run. None is left out, and `runs` shows it."""
    known = [value for value in values if value is not None]
    if not known:
        return Spread(None, None, None, None, 0)
    deviation = stdev(known) if len(known) > 1 else None
    return Spread(fmean(known), deviation, min(known), max(known), len(known))


@dataclass(frozen=True)
class Interval:
    """The mean difference and its 95 % interval, None for fewer than two runs."""

    mean: float | None
    low: float | None
    high: float | None
    runs: int

    @property
    def above_zero(self) -> bool:
        return self.low is not None and self.low > 0


def difference(first: Sequence[float | None], second: Sequence[float | None]) -> Interval:
    """First minus second, run by run, for two systems on the same seeds in the same order. Runs in
    which one of them has no value are left out. By Student's t, with one degree of freedom less
    than there are runs."""
    differences = [
        one - other
        for one, other in zip(first, second, strict=True)
        if one is not None and other is not None
    ]
    runs = len(differences)
    if runs < 2:
        return Interval(differences[0] if differences else None, None, None, runs)
    mean = fmean(differences)
    reach = float(student.ppf((1 + CONFIDENCE) / 2, runs - 1)) * stdev(differences) / sqrt(runs)
    return Interval(mean, mean - reach, mean + reach, runs)
