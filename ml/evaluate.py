"""Chooses values for the rules and the score on the tuning seeds, and works out the results on the
test seeds. All of it is about simulated packs. Run it as "bash app.sh evaluate ...":

    tune      writes results/detection/tuning.json: every combination of values, and the choice
    test      writes results/detection/test.json, with the present values and with the chosen ones.
              Only with everything committed, and only if the tuning seeds still give the
              committed choice, which is worked out again first
    tables    makes the tables and charts from these two files (tables.py)
    --check   works all of it out again and compares every byte. Changes no file

This file decides figures too. If it is changed, "tune" must run again before "test" (made_with).
"""

import hashlib
import json
import platform
import subprocess
import sys
from collections.abc import Iterator, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from fractions import Fraction
from functools import cache
from importlib import import_module
from importlib.metadata import version
from importlib.util import find_spec
from itertools import product
from multiprocessing import get_context
from pathlib import Path
from statistics import median

import measures
import replay
import simulate
import train
from measures import Counts, Values, Warning
from replay import SCORE, SEVERITY, Evaluation, ScoreLimit, System

ROOT = Path(__file__).parents[1]
FOLDER = "results/detection/"
TUNING, TEST = FOLDER + "tuning.json", FOLDER + "test.json"

# As in the plan. The settings must name the same.
SEEDS = {"tuning": range(2000, 2030), "test": range(3000, 3030)}
# Processes at a time. The output does not depend on it.
WORKERS = 3

# The values that can be chosen, in the order of the plan's table, and the rule that each is for.
RULE_OF = {"wrong_codes": "R3", "devices": "R4", "scans": "R5", "score_percentile": SCORE}
TUNED = ("B", "C", "D", "E")
# Whether the score adds anything: the first of each pair has it and the second has not.
SIDES = ("first", "second")
PAIRS = (("E", "D"), ("C", "B"))
# Which warnings count, by their lowest severity, and for which systems this is worked out.
ALL = {"all": "LOW"}
BY_SEVERITY = {"medium_or_above": "MEDIUM", "high": "HIGH"}
SYSTEMS_BY_SEVERITY = ("B", "D", "E")
# In the simulation an honest buyer first checks at most 180 days after the sale, and again within
# 30 more. So later checks are nearly always those of copies, which favours the score.
SALE_AGE_DAYS = 210
SALE_AGES = ("up_to_210_days", "above_210_days", "no_recorded_sale")
COUNTS = ("tp", "fp", "tn", "fn")
KINDS = ("copied", "honest")

LIBRARIES = ("numpy", "scikit-learn", "scipy")


def main(arguments: Sequence[str]) -> None:
    """Says what is wrong, and ends with an error, by SystemExit."""
    commands = {"tune": tune, "test": test, "tables": tables}
    command, *more = arguments or [""]
    if command not in commands or more not in ([], ["--check"]):
        raise SystemExit("usage: evaluate.py tune|test|tables [--check]")
    commands[command](check=bool(more))


# --- The commands ---


def tune(check: bool) -> None:
    refuse_other_modules()
    seeds = fixed_seeds("tuning")
    if check:
        must_exist(TUNING, "tune")
    content = as_bytes(tuning(seeds))
    refuse_other_modules()  # some are loaded only when they are needed
    finish(TUNING, content, check)


def test(check: bool) -> None:
    refuse_other_modules()
    seeds = fixed_seeds("test")
    chosen = committed_choice()
    refuse_changes(check)
    refuse_another_code(chosen)
    if check:
        must_exist(TEST, "test")
    # The last step before the test seeds, because it takes longest.
    refuse_another_choice(chosen)
    content = as_bytes(testing(seeds, chosen))
    refuse_other_modules()
    finish(TEST, content, check)


def tables(check: bool) -> None:
    if not find_spec("tables"):
        raise SystemExit("The tables do not exist yet: ml/tables.py is still to be written.")
    # Imported only here, so that a change in it needs no new choice.
    import_module("tables").write(check)


def fixed_seeds(purpose: str) -> range:
    """Those of the plan. There is no way to ask for others."""
    seeds = replay.load().seeds(purpose)
    if seeds != SEEDS[purpose]:
        raise SystemExit(
            f"The plan has {len(SEEDS[purpose])} seeds for {purpose}, {span(SEEDS[purpose])}, but "
            f"the settings say {span(seeds)}. Correct ml/evaluation.toml or ml/assumptions.toml."
        )
    return seeds


def check_seeds(purpose: str, seeds: Sequence[int]) -> None:
    """Either exactly those of the plan, or training seeds for trying the program."""
    seeds = list(seeds)
    trial = seeds and len(set(seeds)) == len(seeds) and is_trial(seeds)
    if not trial and seeds != list(SEEDS[purpose]):
        raise ValueError(f"not the seeds for {purpose}: {seeds}")


def is_trial(seeds: Sequence[int]) -> bool:
    return set(seeds) <= set(simulate.seeds("training"))


# --- What "tune" and "test" refuse ---


def refuse_other_modules() -> None:
    """A file in ml/ or backend/ can take the place of one of Python's own modules, also if git
    ignores it. And with another PYTHONPATH, the rules could be those of another copy. Neither would
    show in made_with()."""
    root = ROOT.resolve()
    deciding = {root / name for name in deciding_files()}
    ours = {"app", *(Path(name).stem for name in deciding_files() if name.startswith("ml/"))}
    for name, file in loaded_modules():
        inside = any(file.is_relative_to(root / folder) for folder in ("ml", "backend"))
        installed = inside and ".venv" in file.relative_to(root).parts
        if (inside and not installed or name.split(".")[0] in ours) and file not in deciding:
            raise SystemExit(
                f'The module "{name}" was loaded from {file}. It could change the figures, and '
                "nothing would show it. Remove or rename the file, or, if it is in another "
                "copy of the project, start with: bash app.sh evaluate. Nothing was written."
            )


def loaded_modules() -> list[tuple[str, Path]]:
    files = [(name, getattr(each, "__file__", None)) for name, each in list(sys.modules.items())]
    return [(name, Path(file).resolve()) for name, file in files if file]


# --- What only "test" refuses ---


def committed_choice() -> bytes:
    file = ROOT / TUNING
    if not file.is_file():
        raise SystemExit(
            f"{TUNING} is missing: no values have been chosen yet. Run: bash app.sh evaluate tune, "
            "then commit this file."
        )
    content = file.read_bytes()
    # Not from "git status", which can be told not to look at a file.
    kept = git("show", f"HEAD:{TUNING}", missing=b"")
    if kept != content:
        raise SystemExit(
            f"{TUNING} is not committed as it is now. The choice must be fixed before the test "
            f"seeds are used. Commit it, or bring the earlier one back: git checkout {TUNING}"
        )
    return content


def refuse_changes(check: bool) -> None:
    """Any change counts: a new file can take the place of a module. Only results do not matter
    for a check, which would otherwise not be possible before they are committed."""
    status = git("status", "--porcelain", "-z", "--no-renames", "--untracked-files=all")
    changed = [entry[3:] for entry in status.decode(errors="replace").split("\0") if entry]
    if check:
        changed = [name for name in changed if not name.startswith(FOLDER)]
    if changed:
        raise SystemExit(
            f"Files have changed since the last commit: {some(changed)}. Commit them or undo the "
            "changes first, so that it is certain which code gave the results. Nothing was run."
        )


def refuse_another_code(chosen: bytes) -> None:
    try:
        made = json.loads(chosen)["made_with"]
    except (ValueError, KeyError, TypeError):
        made = None  # not a file of this program at all
    if different := list(differing(made, made_with())):
        raise SystemExit(
            f"{TUNING} was made with other code, settings or versions: {some(different)}. Bring "
            "those back, or run: bash app.sh evaluate tune, then commit the file."
        )


def refuse_another_choice(chosen: bytes) -> None:
    """The file may be one from training seeds, or altered by hand. The test seeds are used only
    once, so nothing is taken on trust."""
    again = as_bytes(tuning(fixed_seeds("tuning")))
    if again != chosen:
        raise SystemExit(
            f"{TUNING} is not what the tuning seeds give. Different: {parts(chosen, again)}. Run: "
            "bash app.sh evaluate tune, then commit the file. The test seeds were not used."
        )


def git(*arguments: str, missing: bytes | None = None) -> bytes:
    """What git prints. If it fails: `missing`, or the end of the program without one."""
    try:
        ran = subprocess.run(["git", *arguments], cwd=ROOT, capture_output=True)
    except FileNotFoundError:
        raise SystemExit("git is missing, so it cannot be seen what is committed.") from None
    if ran.returncode == 0:
        return ran.stdout
    if missing is None:
        raise SystemExit(f"git {arguments[0]} failed: {ran.stderr.decode(errors='replace')}")
    return missing


def some(names: Sequence[str], most: int = 8) -> str:
    more = f" and {len(names) - most} more" if len(names) > most else ""
    return ", ".join(names[:most]) + more


# --- Code, settings and versions ---


def deciding_files() -> list[str]:
    """Every file that can change a figure. A test compares them with what is imported."""
    detection = (ROOT / "backend/app/detection").glob("*.py")
    ours = ("simulate", "replay", "measures", "train", "evaluate")
    data = [simulate.FILE, replay.FILE, replay.SCAN_ONLY_MODEL]
    return sorted(
        [
            "backend/app/__init__.py",
            "backend/app/detection/model.json",
            *(str(file.relative_to(ROOT)) for file in detection),
            *(f"ml/{name}.py" for name in ours),
            *(f"ml/{file.name}" for file in data),
        ]
    )


def made_with() -> dict:
    return {
        "files_sha256": {name: sha256((ROOT / name).read_bytes()) for name in deciding_files()},
        "versions": {"python": platform.python_version()}
        | {name: version(name) for name in LIBRARIES},
    }


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


# --- Files ---


def as_bytes(content: dict) -> bytes:
    return (json.dumps(content, indent=1, allow_nan=False) + "\n").encode()


def must_exist(name: str, command: str) -> None:
    if not (ROOT / name).is_file():
        raise SystemExit(
            f"{name} is missing, so there is nothing to check. Run: bash app.sh evaluate {command}"
        )


def finish(name: str, content: bytes, check: bool) -> None:
    """Writes the file, or only compares it."""
    file = ROOT / name
    if not check:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
        print(f"{name} was written.")
    elif (stored := file.read_bytes()) == content:
        print(f"{name} is the same, byte for byte.")
    else:
        raise SystemExit(
            f"{name} is not what the program gives now. Different: {parts(stored, content)}. "
            "Nothing was changed."
        )


def parts(stored: bytes, content: bytes) -> str:
    try:
        different = list(differing(json.loads(stored), json.loads(content)))
    except ValueError:
        return "the whole file, which is no JSON"
    return some(different) if different else "only spaces, line ends or the order"


def differing(one: object, other: object, place: str = "") -> Iterator[str]:
    """Where two contents of JSON files differ, such as "systems.E.chosen.mean_f1"."""
    if isinstance(one, dict) and isinstance(other, dict):
        for name in one | other:
            inside = f"{place}.{name}" if place else name
            if name in one and name in other:
                yield from differing(one[name], other[name], inside)
            else:
                yield inside
    elif isinstance(one, list) and isinstance(other, list) and len(one) == len(other):
        for number, pair in enumerate(zip(one, other, strict=True)):
            yield from differing(*pair, f"{place}[{number}]")
    elif json.dumps(one) != json.dumps(other):  # 1 and 1.0 are other bytes
        yield place or "everything"


def description(purpose: str, seeds: Sequence[int]) -> str:
    what = {
        "tuning": "The mean F1 of each combination of values, and the values chosen from them.",
        "test": "How many copied packs each system warns about, and how many honest ones.",
    }[purpose]
    trial = " These are training seeds: a trial of the program and no result." * is_trial(seeds)
    return (
        f"{what} Everything here is about simulated packs, whose buyers and copies behave as the "
        f"project itself assumed (ml/assumptions.toml). Seeds {span(seeds)}, one run each.{trial} "
        "No real buyer, medicine or copy was observed, so nothing here is the accuracy of "
        f"MediShield in the real world. Made by ml/evaluate.py ({purpose})."
    )


def span(seeds: Sequence[int]) -> str:
    return f"{min(seeds)} to {max(seeds)}"


# --- Values ---


def names_of(system: System) -> tuple[str, ...]:
    """The values that this system has."""
    return tuple(name for name, rule in RULE_OF.items() if rule in system.rules)


def combinations(names: Sequence[str], settings: Evaluation) -> list[tuple[float, ...]]:
    """In the order of the table: the last value changes first."""
    return list(product(*(settings.values[name].tried for name in names)))


def present_of(names: Sequence[str], settings: Evaluation) -> tuple[float, ...]:
    return tuple(settings.values[name].present for name in names)


Limits = dict[float, ScoreLimit]


def limits_of(settings: Evaluation) -> dict[str, Limits]:
    """For each system with a score, the limit of every percentile."""
    percentiles = settings.values["score_percentile"].tried
    by_model = {sees: train.limits(model(sees), percentiles) for sees in (True, False)}
    return {
        name: by_model[system.sees_codes]
        for name, system in settings.systems.items()
        if SCORE in system.rules
    }


def values_of(
    names: Sequence[str], numbers: Sequence[float], settings: Evaluation, limits: Limits | None
) -> Values:
    """The present value stands in for one that the system does not have, and changes nothing."""
    every = {name: each.present for name, each in settings.values.items()}
    every |= dict(zip(names, numbers, strict=True))
    percentile = every.pop("score_percentile")
    return Values(**every, score_limit=limits[percentile] if limits else None)


def written(names: Sequence[str], numbers: Sequence[float], limits: Limits | None) -> dict:
    """For a file. A limit of the score is given with its percentile and the model's version."""
    each = dict(zip(names, numbers, strict=True))
    if "score_percentile" in each:
        percentile = each.pop("score_percentile")
        each["score_limit"] = limit_written(percentile, limits[percentile])
    return each


def limit_written(percentile: float, limit: ScoreLimit) -> dict:
    # json writes every digit. It must never be rounded: see train.limits().
    return {"percentile": percentile, "score": limit.score, "model": limit.model}


def read_choice(
    name: str, stored: dict, settings: Evaluation, limits: Limits | None
) -> tuple[float, ...]:
    """The chosen numbers from tuning.json. A ValueError if they were never tried, or if the limit
    is not the one that the training gives."""
    names = names_of(settings.systems[name])
    plain = dict(stored)
    if "score_limit" in plain:
        plain["score_percentile"] = plain.pop("score_limit")["percentile"]
    numbers = tuple(plain.get(each) for each in names)
    if set(plain) != set(names) or numbers not in combinations(names, settings):
        raise ValueError(f"system {name}: values that were not tried: {stored}")
    if written(names, numbers, limits) != stored:
        raise ValueError(f"system {name}: not the limit of its percentile: {stored}")
    return numbers


# --- Tuning ---


def tuning(
    seeds: Sequence[int], assumed: simulate.Assumptions | None = None, workers: int = WORKERS
) -> dict:
    """The content of tuning.json."""
    check_seeds("tuning", seeds)
    assumed = assumed or simulate.load()
    made, settings = made_with(), replay.load()
    limits = limits_of(settings)
    names = {name: names_of(settings.systems[name]) for name in TUNED}
    tried = {name: combinations(names[name], settings) for name in TUNED}
    jobs = [
        TuningRun(
            assumed,
            seed,
            {
                name: [
                    values_of(names[name], numbers, settings, limits.get(name))
                    for numbers in tried[name]
                ]
                for name in TUNED
            },
        )
        for seed in seeds
    ]
    counted = in_processes(tallies, jobs, workers)

    systems = {}
    for name in TUNED:
        runs = [run[name] for run in counted]
        means = {
            numbers: mean_f1(counts)
            for numbers, counts in zip(tried[name], zip(*runs, strict=True), strict=True)
        }
        present = present_of(names[name], settings)
        chosen = choose(means, present)
        systems[name] = {
            "title": settings.systems[name].title,
            "present": {
                "values": written(names[name], present, limits.get(name)),
                "mean_f1": float(means[present]),
            },
            "chosen": {
                "values": written(names[name], chosen, limits.get(name)),
                "mean_f1": float(means[chosen]),
                "combinations_with_this_mean": list(means.values()).count(means[chosen]),
                "values_that_differ_from_the_present_ones": places(chosen, present),
            },
            "combinations": [
                dict(zip(names[name], numbers, strict=True)) | {"mean_f1": float(mean)}
                for numbers, mean in means.items()
            ],
        }
    return {
        "description": description("tuning", seeds),
        "made_with": made,
        "seeds": list(seeds),
        "packs_per_run": assumed.packs,
        "rule_of_choice": "The highest mean F1 over the runs, compared exactly. Of equal ones, the "
        "one that differs from the present values in the fewest places, and then the first in the "
        "order of the list.",
        "score_limits": {
            name: [limit_written(percentile, limit) for percentile, limit in each.items()]
            for name, each in limits.items()
        },
        "systems": systems,
    }


@dataclass(frozen=True)
class TuningRun:
    assumed: simulate.Assumptions
    seed: int
    # For each system, every combination.
    tried: dict[str, list[Values]]


def tallies(job: TuningRun) -> dict[str, list[Counts]]:
    systems = replay.load().systems
    _, seen = replayed(job.assumed, job.seed)
    return {
        name: [
            measures.tally(seen[systems[name].sees_codes], systems[name], each) for each in tried
        ]
        for name, tried in job.tried.items()
    }


def mean_f1(runs: Sequence[Counts]) -> Fraction:
    """Over the runs, as an exact fraction. So equal means are equal, however they are added up."""
    if any(each.f1 is None for each in runs):
        raise ValueError("a run without a value for F1: it has neither a copied pack nor a warning")
    return sum(Fraction(2 * each.tp, 2 * each.tp + each.fp + each.fn) for each in runs) / len(runs)


def choose(means: Mapping[tuple, Fraction], present: tuple) -> tuple:
    """The combination with the highest mean. Of equal ones, the one that differs from the present
    one in the fewest places, and then the first."""
    # min() takes the first of equal ones.
    return min(means, key=lambda numbers: (-means[numbers], places(numbers, present)))


def places(one: tuple, other: tuple) -> int:
    return sum(a != b for a, b in zip(one, other, strict=True))


# --- One run ---


@cache
def model(sees_codes: bool) -> replay.Model:
    return replay.load_model(sees_codes)


def replayed(
    assumed: simulate.Assumptions, seed: int
) -> tuple[list[simulate.Simulated], dict[bool, list[replay.Peaks]]]:
    """The packs of a run, and what a system that sees the codes, and one that does not, make of
    them."""
    packs = simulate.run(assumed, seed)
    return packs, {
        sees: [replay.peaks(each, model(sees)) for each in packs] for sees in (True, False)
    }


def in_processes(work, jobs: Sequence, workers: int) -> list:
    """In the order of the jobs, so the number of processes changes nothing."""
    if workers == 1:
        return [work(job) for job in jobs]
    # "fork": the processes are copies of this one, and with it of what a test has replaced.
    with ProcessPoolExecutor(workers, mp_context=get_context("fork")) as pool:
        return list(pool.map(work, jobs))


# --- The test ---

# In test.json, so that it can be read alone. After a dot in a name comes a part: an attack, a rule,
# copied or honest packs, or a place in the list.
LEGEND = {
    "spread": "Over the runs: mean, standard deviation of a sample, smallest and largest. Its "
    "'runs' is the number of runs that have a value. null: there was nothing to measure, such as "
    "the precision without any warning.",
    "each_run": "The value of each run, in the order of the seeds.",
    "differences": "The first system minus the second, run by run, with the 95 % interval of the "
    "mean (Student's t). Its 'runs' is the number of runs in which both have a value. "
    "'tp' are the extra copied packs found and 'fp' the extra false alarms. "
    "'adds_to_f1' is true only if the whole interval for F1 is above 0. With the chosen values the "
    "two systems can also differ in the limits of their rules, not only in the score.",
    "all": "Warnings of every severity count.",
    "medium_or_above": "Only warnings by rules of severity Medium or High count, as if the system "
    "had no other rules. The score is Low, so it does not count.",
    "high": "The same with only the rules of severity High.",
    "copied": "Packs of which copies are sold.",
    "honest": "Packs without copies.",
    "copied_with_a_checked_copy": "Copied packs of which somebody checked at least one copy.",
    "honest_and_checked": "Honest packs that somebody checked.",
    "copied_by_attack": "Copied packs by the kind of attack.",
    "tp": "Copied packs with a warning.",
    "fp": "Honest packs with a warning.",
    "tn": "Honest packs without a warning, also those that nobody checked.",
    "fn": "Copied packs without a warning, also those of which nobody checked a copy.",
    "precision": "tp / (tp + fp).",
    "recall": "tp / (tp + fn).",
    "f1": "2 tp / (2 tp + fp + fn).",
    "false_alarm_rate": "fp / (fp + tn), over all honest packs.",
    "recall_by_attack": "Recall over the copied packs of one kind of attack.",
    "recall_if_a_copy_was_checked": "Recall over copied_with_a_checked_copy.",
    "false_alarm_rate_if_checked": "False alarm rate over honest_and_checked.",
    "packs_by_rule": "Packs that this rule warned about: copied, honest, and the copied ones by "
    "attack. A pack can count for several rules. 0 for a rule that the system does not have "
    "or that does not count here (see medium_or_above and high).",
    "only_this_rule": "Packs that this rule warned about and no other rule that counts here, by "
    "the end of the run. Under medium_or_above and high, a rule of a lower severity can have "
    "warned about them too.",
    "only_score": "Packs that only the score warned about, by the age of the sale at that moment. "
    "no_recorded_sale: none was recorded by then. by_luck: those of the copied ones that were "
    "warned about before any copy was checked. They are in the ages too.",
    "by_luck": "Copied packs with a warning before any copy was checked, also if none ever was. "
    "They are in tp too.",
    "by_luck_by_rule": "The same by the rule that warned so early. A pack can count for several.",
    "by_luck_by_attack": "The same by the kind of attack.",
    "days": "Mean time from the first check of a copy to the first warning, or new evidence for an "
    "open one, from then on. Only over the packs in 'followed'.",
    "days_median": "The median of the same times.",
    "checks_of_copies": "Mean number of checks of copies in the same time. The check that led to "
    "the warning counts, so 1 is the least.",
    "found_at_the_first_check_of_a_copy": "Packs in 'followed' for which this number is 1, also "
    "if there was a warning before and only its evidence was new then.",
    "followed": "Copied packs with a warning, or new evidence for one, at or after the first check "
    "of a copy.",
    "first_in_list": "Of the first 10, 20 and 50 packs in the regulator's list, by severity, score "
    "and last time: how many are copied, and how many packs there were, if the list is shorter.",
    "first_in_list_without_score": "The same, ordered by severity and last time only.",
}


@dataclass(frozen=True)
class Asked:
    """One set of figures: a system with its values, and which of its warnings count."""

    kind: str
    system: str
    severity: str
    values: Values


@dataclass(frozen=True)
class TestRun:
    __test__ = False  # pytest would take the name for a test

    assumed: simulate.Assumptions
    seed: int
    asked: tuple[Asked, ...]


# The figures of one run by their names. A part follows a dot: "recall_by_attack.LABEL_ONLY".
Flat = dict[str, float | None]


def testing(
    seeds: Sequence[int],
    tuned: bytes,
    assumed: simulate.Assumptions | None = None,
    workers: int = WORKERS,
) -> dict:
    """The content of test.json. `tuned`: that of tuning.json, with the choice."""
    check_seeds("test", seeds)
    assumed = assumed or simulate.load()
    made, settings = made_with(), replay.load()
    systems, limits = settings.systems, limits_of(settings)
    choice = json.loads(tuned)["systems"]
    numbers = {
        "present": {
            name: present_of(names_of(system), settings) for name, system in systems.items()
        },
        "chosen": {
            name: read_choice(name, choice[name]["chosen"]["values"], settings, limits.get(name))
            for name in TUNED
        },
    }
    asked = tuple(
        Asked(kind, name, severity, values_of(names_of(systems[name]), each, settings, limit))
        for kind, of_kind in numbers.items()
        for name, each in of_kind.items()
        for limit in [limits.get(name)]
        for severity in ALL | (BY_SEVERITY if name in SYSTEMS_BY_SEVERITY else {})
    )
    # The variations are run with the present values, and with all warnings.
    usual = tuple(each for each in asked if each.kind == "present" and each.severity in ALL)
    variations = [(name, value) for name, each in settings.variations.items() for value in each]

    jobs = [TestRun(assumed, seed, asked) for seed in seeds]
    for name, value in variations:
        jobs += [TestRun(varied(assumed, name, value), seed, usual) for seed in seeds]
    found = in_processes(one_run, jobs, workers)
    groups = [found[start : start + len(seeds)] for start in range(0, len(found), len(seeds))]
    main_runs, varied_runs = groups[0], groups[1:]

    return {
        "description": description("test", seeds),
        "legend": LEGEND,
        "made_with": made,
        "tuning_sha256": sha256(tuned),
        "seeds": list(seeds),
        "packs_per_run": assumed.packs,
        "systems": {name: asdict(system) for name, system in systems.items()},
        "values": {
            kind: {
                name: written(names_of(systems[name]), each, limits.get(name))
                for name, each in of_kind.items()
            }
            for kind, of_kind in numbers.items()
        },
        "packs": packs_of(main_runs),
        "results": {
            "present": results(main_runs, "present"),
            "chosen": results(main_runs, "chosen"),
        },
        "differences": {
            "present": differences(main_runs, "present"),
            "chosen": differences(main_runs, "chosen"),
        },
        "variations": [
            {
                "assumption": name,
                "present": assumption(assumed, name),
                "value": value,
                "attacks": varied(assumed, name, value).attacks,
                "packs": packs_of(runs),
                "results": results(runs, "present"),
                "differences": differences(runs, "present"),
            }
            for (name, value), runs in zip(variations, varied_runs, strict=True)
        ],
    }


def assumption(assumed: simulate.Assumptions, name: str) -> float:
    return assumed.attacks[name] if name in assumed.attacks else getattr(assumed, name)


def varied(assumed: simulate.Assumptions, name: str, value: float) -> simulate.Assumptions:
    """With one other number. If it is the share of an attack, the others keep their proportion."""
    if name in assumed.attacks:
        others = 1 - assumed.attacks[name]
        attacks = {
            attack: value if attack == name else share / others * (1 - value)
            for attack, share in assumed.attacks.items()
        }
        return simulate.checked(replace(assumed, attacks=attacks))
    return simulate.checked(replace(assumed, **{name: value}))


@dataclass(frozen=True)
class Run:
    # How many packs of each sort there are.
    packs: Flat
    figures: dict[tuple[str, str, str], Flat]


def one_run(job: TestRun) -> Run:
    systems = replay.load().systems
    packs, seen = replayed(job.assumed, job.seed)
    return Run(
        packs=sorts(seen[True]),
        figures={
            (each.kind, each.system, each.severity): figures_of(
                packs, seen[systems[each.system].sees_codes], systems[each.system], each
            )
            for each in job.asked
        },
    )


def sorts(peaks: Sequence[replay.Peaks]) -> Flat:
    copied = [each for each in peaks if each.copied]
    honest = [each for each in peaks if not each.copied]
    return {
        "copied": len(copied),
        "honest": len(honest),
        "copied_with_a_checked_copy": sum(bool(each.copy_checks) for each in copied),
        "honest_and_checked": sum(each.checked for each in honest),
    } | {
        f"copied_by_attack.{attack}": sum(each.attack == attack for each in copied)
        for attack in measures.ATTACKS
    }


def figures_of(
    packs: Sequence[simulate.Simulated],
    peaks: Sequence[replay.Peaks],
    system: System,
    asked: Asked,
) -> Flat:
    least = (ALL | BY_SEVERITY)[asked.severity]
    warnings = [measures.warned(each, system, asked.values, least) for each in peaks]
    flat = flattened(measures.figures(peaks, warnings))
    flat |= by_rule_and_attack(peaks, warnings)
    flat |= more_on_delays(peaks, warnings)
    if SCORE in system.rules and asked.severity in ALL:
        flat |= only_score(packs, peaks, warnings)
    return flat


def flattened(figures: measures.Figures) -> Flat:
    counts = figures.counts
    flat = {name: getattr(counts, name) for name in COUNTS}
    flat |= {
        "precision": counts.precision,
        "recall": counts.recall,
        "f1": counts.f1,
        "false_alarm_rate": counts.false_alarm_rate,
    }
    for attack, recall in figures.recall_by_attack.items():
        flat[f"recall_by_attack.{attack}"] = recall
    flat["recall_if_a_copy_was_checked"] = figures.recall_if_a_copy_was_checked
    flat["false_alarm_rate_if_checked"] = figures.false_alarm_rate_if_checked
    for rule, (copied, honest) in figures.packs_by_rule.items():
        flat |= {f"packs_by_rule.{rule}.copied": copied, f"packs_by_rule.{rule}.honest": honest}
    for name in ("days", "checks_of_copies", "followed", "by_luck"):
        flat[name] = getattr(figures, name)
    for name in ("first_in_list", "first_in_list_without_score"):
        for number, listed in getattr(figures, name).items():
            flat |= {
                f"{name}.{number}.copied": listed.copied,
                f"{name}.{number}.packs": listed.packs,
            }
    return flat


def by_rule_and_attack(
    peaks: Sequence[replay.Peaks], warnings: Sequence[Warning | None]
) -> dict[str, int]:
    """Which rule finds which attack, what each rule adds, and whose luck it was."""
    names = [f"packs_by_rule.{rule}.{attack}" for rule in SEVERITY for attack in measures.ATTACKS]
    names += [f"only_this_rule.{rule}.{kind}" for rule in SEVERITY for kind in KINDS]
    names += [f"by_luck_by_rule.{rule}" for rule in SEVERITY]
    names += [f"by_luck_by_attack.{attack}" for attack in measures.ATTACKS]
    counted = dict.fromkeys(names, 0)
    for each, warning in zip(peaks, warnings, strict=True):
        if not warning:
            continue
        if each.copied:
            for rule in warning.rules:
                counted[f"packs_by_rule.{rule}.{each.attack}"] += 1
        if len(warning.rules) == 1:
            [rule] = warning.rules
            counted[f"only_this_rule.{rule}.{kind_of(each)}"] += 1
        early = measures.early_rules(each, warning)
        for rule in early:
            counted[f"by_luck_by_rule.{rule}"] += 1
        if early:
            counted[f"by_luck_by_attack.{each.attack}"] += 1
    return counted


def more_on_delays(peaks: Sequence[replay.Peaks], warnings: Sequence[Warning | None]) -> Flat:
    """Beside the means of measures.py, because a few long delays can move a mean far.
    "Found" includes packs that had a warning before and only got new evidence then."""
    both = zip(peaks, warnings, strict=True)
    delays = [each for one, warning in both if warning and (each := measures.delay(one, warning))]
    return {
        "days_median": median(days for days, _ in delays) if delays else None,
        "found_at_the_first_check_of_a_copy": sum(checks == 1 for _, checks in delays),
    }


def only_score(
    packs: Sequence[simulate.Simulated],
    peaks: Sequence[replay.Peaks],
    warnings: Sequence[Warning | None],
) -> dict[str, int]:
    """Packs that no rule warned about, by the age of the sale at the first warning."""
    names = {"copied": (*SALE_AGES, "by_luck"), "honest": SALE_AGES}
    counted = {f"only_score.{kind}.{name}": 0 for kind in KINDS for name in names[kind]}
    for pack, each, warning in zip(packs, peaks, warnings, strict=True):
        if warning and set(warning.rules) == {SCORE}:
            age = sale_age(pack.pack.sale_at, warning.at)
            counted[f"only_score.{kind_of(each)}.{age}"] += 1
            if measures.early_rules(each, warning):
                counted["only_score.copied.by_luck"] += 1
    return counted


def kind_of(peaks: replay.Peaks) -> str:
    return "copied" if peaks.copied else "honest"


def sale_age(sale_at: datetime | None, at: datetime) -> str:
    """As far as the system knew of the sale at that moment."""
    recent, old, unknown = SALE_AGES
    if sale_at is None or sale_at > at:
        return unknown
    return recent if at - sale_at <= timedelta(days=SALE_AGE_DAYS) else old


# --- All runs together ---


def packs_of(runs: Sequence[Run]) -> dict:
    return together([run.packs for run in runs])


def results(runs: Sequence[Run], kind: str) -> dict:
    """For each system, and for each choice of severities."""
    collected: dict[str, dict] = {}
    for key in runs[0].figures:
        of_kind, name, severity = key
        if of_kind == kind:
            of_system = collected.setdefault(name, {})
            of_system[severity] = together([run.figures[key] for run in runs])
    return collected


def together(runs: Sequence[Flat]) -> dict:
    """The spread of every figure, and its value in each run, in the order of the seeds. All of them
    are kept, because the test seeds are used only once."""
    each_run = {name: [run[name] for run in runs] for name in runs[0]}
    return {
        "spread": {name: asdict(measures.spread(values)) for name, values in each_run.items()},
        "each_run": each_run,
    }


COMPARED = ("f1", "tp", "fp", "precision", "recall", "false_alarm_rate")


def differences(runs: Sequence[Run], kind: str) -> list[dict]:
    """What the score adds: tp are the extra copies found, and fp the extra false alarms."""
    compared = []
    for pair in PAIRS:
        one, other = ([run.figures[kind, name, "all"] for run in runs] for name in pair)
        intervals = {
            name: measures.difference([each[name] for each in one], [each[name] for each in other])
            for name in COMPARED
        }
        compared.append(
            dict(zip(SIDES, pair, strict=True))
            | {
                # By the plan: only if the whole interval is above 0.
                "adds_to_f1": intervals["f1"].above_zero,
                "figures": {name: asdict(each) for name, each in intervals.items()},
            }
        )
    return compared


if __name__ == "__main__":
    main(sys.argv[1:])
