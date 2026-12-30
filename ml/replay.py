"""Takes one simulated pack through its checks, as the application judges it: after each check, from
what was known then. Keeps what each rule and the score reached, and when, so that other limits can
be tried without judging again (measures.py).
"""

import re
import tomllib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

import simulate
from app.detection import features, forest
from app.detection.checks import Check, Pack
from app.detection.rules import (
    SCAN_MINUTES,
    WRONG_CODE_HOURS,
    count_devices,
    count_scans_after_use,
    count_wrong_codes,
)

FILE = Path(__file__).with_name("evaluation.toml")
# The model for the systems that do not see codes. The API never reads it.
SCAN_ONLY_MODEL = Path(__file__).with_name("scan-only-model.json")

SCORE = "SCORE"
# As in the application, where rules.py and services/alerts.py name them.
SEVERITY = {
    "R1": "HIGH",
    "R2": "HIGH",
    "R3": "MEDIUM",
    "R4": "MEDIUM",
    "R5": "LOW",
    "R6": "LOW",
    SCORE: "LOW",
}
# They need a code that was entered, or a use.
CODE_RULES = {"R1", "R2", "R3", "R6"}
# As in services/alerts.py, which imports the database. The simulation stays far below it.
MOST_CHECKS = 500


# --- What is compared: evaluation.toml ---


@dataclass(frozen=True)
class System:
    title: str
    rules: tuple[str, ...]
    sees_codes: bool


@dataclass(frozen=True)
class Tried:
    present: float
    tried: tuple[float, ...]


@dataclass(frozen=True)
class Evaluation:
    runs: dict[str, int]
    systems: dict[str, System]
    values: dict[str, Tried]
    variations: dict[str, tuple[float, ...]]

    def seeds(self, purpose: str) -> range:
        return simulate.seeds(purpose)[: self.runs[purpose]]


def load(path: Path = FILE) -> Evaluation:
    """A missing or unknown name is a TypeError or a ValueError."""
    read = Evaluation(**tomllib.loads(path.read_text()))
    names("runs", read.runs, {"tuning", "test"})
    names("systems", read.systems, set("ABCDE"))
    names("values", read.values, {"wrong_codes", "devices", "scans", "score_percentile"})
    names("variations", read.variations, {"copied_packs", "buyers_who_check", simulate.LABEL_ONLY})
    for purpose, number in read.runs.items():
        if type(number) is not int or not 1 <= number <= len(simulate.seeds(purpose)):
            raise ValueError(f"{purpose}: no possible number of seeds: {number}")
    return Evaluation(
        runs=read.runs,
        systems={name: read_system(name, System(**each)) for name, each in read.systems.items()},
        values={name: read_tried(name, Tried(**each)) for name, each in read.values.items()},
        variations={name: read_shares(name, each) for name, each in read.variations.items()},
    )


def names(what: str, found: Iterable[str], expected: set[str]) -> None:
    if set(found) != expected:
        raise ValueError(f"{what}: unknown or missing names: {sorted(set(found) ^ expected)}")


def read_system(name: str, system: System) -> System:
    if type(system.sees_codes) is not bool:
        raise ValueError(f"system {name}: sees_codes is true or false")
    allowed = set(SEVERITY) if system.sees_codes else set(SEVERITY) - CODE_RULES
    if len(set(system.rules)) != len(system.rules) or not set(system.rules) <= allowed:
        raise ValueError(f"system {name}: rules it cannot have: {system.rules}")
    return replace(system, rules=tuple(system.rules))


def read_tried(name: str, value: Tried) -> Tried:
    if len(set(value.tried)) != len(value.tried) or value.present not in value.tried:
        raise ValueError(f"{name}: a value twice, or the present one is not tried")
    for each in value.tried:
        possible = 0 < each < 100 if name == "score_percentile" else type(each) is int and each >= 1
        if not possible:
            raise ValueError(f"{name}: not possible: {each}")
    return replace(value, tried=tuple(value.tried))


def read_shares(name: str, shares: list[float]) -> tuple[float, ...]:
    if not shares or not all(0 <= share <= 1 for share in shares):
        raise ValueError(f"{name}: no shares from 0 to 1: {shares}")
    return tuple(shares)


# --- What a system sees ---


def without_codes(pack: Pack) -> Pack:
    """The pack as if its label had no scratch code: the scans and the sale only."""
    scans = [check for check in pack.checks if check.stage == "SCAN"]
    return Pack(scans, pack.sale_at, used_at=None, used_by=None)


def moments(pack: Pack) -> Iterator[Pack]:
    """The pack after each of its checks, with what was known then. In the application, a sale or a
    use that is still to come has no row yet."""
    if len(pack.checks) > MOST_CHECKS:
        raise ValueError(f"the application would read only {MOST_CHECKS} checks of this pack")
    for number, last in enumerate(pack.checks, 1):
        sold = pack.sale_at is not None and pack.sale_at <= last.at
        used = pack.used_at is not None and pack.used_at <= last.at
        yield Pack(
            pack.checks[:number],
            pack.sale_at if sold else None,
            pack.used_at if used else None,
            pack.used_by if used else None,
        )


def reached(known: Pack) -> dict[str, int]:
    """What each rule compares with its limit, at the newest check. As in rules.judge(), which has
    its limits built in; a test compares the two."""
    checks = known.checks
    now = checks[-1].at
    last_hours = since(now - timedelta(hours=WRONG_CODE_HOURS), checks)
    last_minutes = since(now - timedelta(minutes=SCAN_MINUTES), checks)
    return {
        "R1": sum(check.result == "ALREADY_USED" for check in checks),
        "R2": sum(check.result == "NO_SALE" for check in checks),
        "R3": count_wrong_codes(last_hours),
        "R4": count_devices(checks),
        "R5": sum(check.stage == "SCAN" for check in last_minutes),
        "R6": count_scans_after_use(known, checks),
    }


def since(start: datetime, checks: Iterable[Check]) -> list[Check]:
    return [check for check in checks if check.at >= start]


# --- The two models ---


@dataclass(frozen=True)
class ScoreLimit:
    """A score above it is a warning. It counts for one model only, so it goes with its version."""

    score: float
    model: str

    def __post_init__(self) -> None:
        if not 0 < self.score < 1:
            raise ValueError(f"no score, perhaps a percentile: {self.score}")


@dataclass(frozen=True)
class Model:
    """A forest, and whether it was made from packs with codes. Refuses the wrong one of the two."""

    forest: forest.Forest
    sees_codes: bool

    def __post_init__(self) -> None:
        # Without codes these are always 0, and no tree can ask about them. With codes, some do.
        columns = {features.NAMES.index(name) for name in ("wrong_codes", "scans_after_use")}
        asks = any(not columns.isdisjoint(tree.feature) for tree in self.forest.trees)
        if asks != self.sees_codes:
            raise ValueError("the model was made for the other way of seeing a pack")

    @property
    def limit(self) -> ScoreLimit:
        """The present one."""
        return ScoreLimit(self.forest.limit, self.forest.version)


def load_model(sees_codes: bool) -> Model:
    return Model(forest.load(forest.MODEL if sees_codes else SCAN_ONLY_MODEL), sees_codes)


# --- What was reached, and when ---


@dataclass(frozen=True)
class Peaks:
    """All that measures.py needs to know of one pack, for one model and its way of seeing it."""

    # The version of the model.
    model: str
    sees_codes: bool
    copied: bool
    attack: str | None
    # Whether anybody checked the pack.
    checked: bool
    # The time of every check of a copy, also of those that the system does not see. So the time to
    # a warning is counted alike for all systems. For the figures only: no system is given it.
    copy_checks: tuple[datetime, ...]
    # For each rule and the score, every moment at which its value changed, with the new value. A
    # rule with a time window can also fall.
    changes: dict[str, tuple[tuple[datetime, float], ...]]
    # The highest of these values. 0 without a check.
    highest: dict[str, float]


def peaks(simulated: simulate.Simulated, model: Model) -> Peaks:
    """The model says whether the codes are seen."""
    pack = simulated.pack
    changes = judged(pack if model.sees_codes else without_codes(pack), model.forest)
    return Peaks(
        model=model.forest.version,
        sees_codes=model.sees_codes,
        copied=simulated.copied,
        attack=simulated.attack,
        checked=bool(pack.checks),
        copy_checks=copy_checks(pack),
        changes=changes,
        highest={
            rule: max((value for _, value in values), default=0) for rule, values in changes.items()
        },
    )


def judged(pack: Pack, model: forest.Forest) -> dict[str, tuple[tuple[datetime, float], ...]]:
    """Peaks.changes. Gets the pack alone, without a word on whether it is copied."""
    changes: dict[str, list[tuple[datetime, float]]] = {rule: [] for rule in SEVERITY}
    for known in moments(pack):
        now = known.checks[-1].at
        values = reached(known) | {SCORE: model.score(features.of(known, now))}
        for rule, value in values.items():
            before = changes[rule][-1][1] if changes[rule] else 0
            if value != before:
                changes[rule].append((now, value))
    return {rule: tuple(values) for rule, values in changes.items()}


GENUINE = re.compile(r"(family of )?buyer|buyer, new device|somebody before the sale")
COPY = re.compile(r"(family of )?copy \d+|copy \d+, new device")


def copy_checks(pack: Pack) -> tuple[datetime, ...]:
    """When a copy was checked. The one place that knows how simulate.py names its devices, and only
    for the figures. Raises for another name, so that a new one is not taken for a genuine pack."""
    for check in pack.checks:
        if not GENUINE.fullmatch(check.device) and not COPY.fullmatch(check.device):
            raise ValueError(f"a device with an unknown name: {check.device}")
    return tuple(check.at for check in pack.checks if COPY.fullmatch(check.device))
