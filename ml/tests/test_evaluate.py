"""The choice of the values, the working-out for the test, and what is refused. Only training seeds
are used (conftest.py sees to it), and nothing here says how many copied packs a system finds.
"""

import ast
import json
import os
import shutil
import subprocess
import sys
from dataclasses import replace
from datetime import timedelta
from fractions import Fraction
from importlib.metadata import packages_distributions, version
from math import isclose
from pathlib import Path

import pytest

import evaluate
import measures
import replay
import simulate
import train
from measures import Counts

SETTINGS = replay.load()
SYSTEMS = SETTINGS.systems
# Fewer packs, so that the tests are fast.
SMALL = replace(simulate.load(), packs=250, copied_packs=0.2)
SEEDS = range(1010, 1013)
ML = Path(evaluate.__file__).parent


@pytest.fixture(scope="module")
def tuned():
    return evaluate.tuning(SEEDS, SMALL)


@pytest.fixture(scope="module")
def other_choice(tuned):
    """As tuned, but every chosen value is another one than the present one. So a mix of the two
    sets of values is noticed."""
    changed = json.loads(json.dumps(tuned))
    for name, system in changed["systems"].items():
        values = system["chosen"]["values"]
        for value, number in (("wrong_codes", 2), ("devices", 3), ("scans", 4)):
            if value in values:
                values[value] = number
        if "score_limit" in values:
            values["score_limit"] = changed["score_limits"][name][1]
            assert values["score_limit"]["percentile"] == 95
    return changed


@pytest.fixture(scope="module")
def tested(other_choice):
    return evaluate.testing(SEEDS, evaluate.as_bytes(other_choice), SMALL)


# --- The choice ---


def table(**means):
    """Made-up means for two values: a3_b10=... is the combination a=3, b=10."""
    return {
        tuple(int(part[1:]) for part in name.split("_")): Fraction(mean)
        for name, mean in means.items()
    }


def test_the_highest_mean_is_chosen():
    means = table(a1_b1="0.5", a1_b2="0.7", a2_b1="0.6", a2_b2="0.6")
    assert evaluate.choose(means, present=(2, 1)) == (1, 2)


def test_of_equal_ones_the_nearest_to_the_present_values_is_chosen():
    means = table(a1_b1="0.7", a1_b2="0.7", a2_b2="0.7", a2_b1="0.6")
    assert evaluate.choose(means, present=(2, 1)) == (1, 1)
    assert evaluate.choose(means | table(a2_b1="0.7"), present=(2, 1)) == (2, 1)


def test_the_number_of_places_counts_and_not_how_far_away_a_value_is():
    means = table(a2_b2="0.7", a9_b1="0.7")
    assert evaluate.choose(means, present=(1, 1)) == (9, 1)


def test_of_equally_near_ones_the_first_in_the_table_is_chosen():
    means = table(a3_b1="0.7", a1_b1="0.7", a2_b9="0.7")
    assert evaluate.choose(means, present=(2, 1)) == (3, 1)


def test_a_tie_is_no_matter_of_rounding():
    # The same three runs in another order. As floating point numbers their sums differ.
    runs = [Counts(1, 9, 0, 9), Counts(1, 4, 0, 4), Counts(3, 7, 0, 7)]
    first = evaluate.mean_f1(runs)
    second = evaluate.mean_f1([runs[2], runs[1], runs[0]])
    floats = [each.f1 for each in runs]
    assert floats[0] + floats[1] + floats[2] != floats[2] + floats[1] + floats[0]
    assert first == second == Fraction(1, 5)
    # And a difference that a floating point number cannot hold is still a difference.
    tiny = Fraction(1, 10**30)
    assert evaluate.choose({(1,): first, (2,): first + tiny}, present=(1,)) == (2,)


def test_the_mean_is_that_of_the_runs_and_not_of_all_packs():
    runs = [Counts(1, 0, 9, 0), Counts(0, 0, 9, 100)]
    assert evaluate.mean_f1(runs) == Fraction(1, 2)


def test_a_run_without_a_value_for_f1_is_an_error():
    with pytest.raises(ValueError, match="F1"):
        evaluate.mean_f1([Counts(1, 1, 1, 1), Counts(0, 0, 9, 0)])


def test_every_system_tries_only_the_values_that_it_has():
    names = {name: evaluate.names_of(system) for name, system in SYSTEMS.items()}
    assert names == {
        "A": (),
        "B": ("devices", "scans"),
        "C": ("devices", "scans", "score_percentile"),
        "D": ("wrong_codes", "devices", "scans"),
        "E": ("wrong_codes", "devices", "scans", "score_percentile"),
    }
    tried = {name: evaluate.combinations(names[name], SETTINGS) for name in "BCDE"}
    assert {name: len(each) for name, each in tried.items()} == {
        "B": 25,
        "C": 125,
        "D": 100,
        "E": 500,
    }
    # In the order of the table: the first value changes last.
    assert tried["B"][:6] == [(2, 3), (2, 4), (2, 5), (2, 6), (2, 8), (3, 3)]
    assert tried["E"][:2] == [(2, 2, 3, 90), (2, 2, 3, 95)]


# --- tuning.json ---


def test_the_means_in_the_file_are_those_of_the_figures(tuned):
    """A few combinations again, on another way: figures() in place of tally()."""
    models = {sees: replay.load_model(sees) for sees in (True, False)}
    runs = [simulate.run(SMALL, seed) for seed in SEEDS]
    for name in "BCDE":
        system = SYSTEMS[name]
        model = models[system.sees_codes]
        limits = train.limits(model, SETTINGS.values["score_percentile"].tried)
        for each in tuned["systems"][name]["combinations"][::41]:
            values = measures.Values(
                each.get("wrong_codes", 3),
                each["devices"],
                each["scans"],
                limits[each["score_percentile"]] if name in "CE" else None,
            )
            f1 = []
            for packs in runs:
                peaks = [replay.peaks(pack, model) for pack in packs]
                warnings = [measures.warned(pack, system, values) for pack in peaks]
                f1.append(measures.figures(peaks, warnings).counts.f1)
            assert each["mean_f1"] == pytest.approx(sum(f1) / len(f1), abs=1e-12)


def test_the_choice_in_the_file_has_the_highest_mean(tuned):
    assert list(tuned["systems"]) == ["B", "C", "D", "E"]
    for name, system in tuned["systems"].items():
        rows = system["combinations"]
        assert len(rows) == len(evaluate.combinations(evaluate.names_of(SYSTEMS[name]), SETTINGS))
        best = max(row["mean_f1"] for row in rows)
        assert system["chosen"]["mean_f1"] == best
        assert system["chosen"]["combinations_with_this_mean"] >= 1
        assert row_of(system["chosen"], rows)["mean_f1"] == best
        assert row_of(system["present"], rows)["mean_f1"] == system["present"]["mean_f1"]
    present = tuned["systems"]["E"]["present"]["values"]
    assert present == {
        "wrong_codes": 3,
        "devices": 4,
        "scans": 6,
        "score_limit": {
            "percentile": 99,
            "score": replay.load_model(True).limit.score,
            "model": replay.load_model(True).forest.version,
        },
    }


def row_of(choice, rows):
    wanted = dict(choice["values"])
    if "score_limit" in wanted:
        wanted["score_percentile"] = wanted.pop("score_limit")["percentile"]
    [row] = [row for row in rows if wanted.items() <= row.items()]
    return row


def test_each_limit_is_written_in_full_with_its_model(tuned):
    assert list(tuned["score_limits"]) == ["C", "E"]
    for name, written in tuned["score_limits"].items():
        model = replay.load_model(SYSTEMS[name].sees_codes)
        limits = train.limits(model, [90, 95, 97, 99, 99.5])
        assert [each["percentile"] for each in written] == [90, 95, 97, 99, 99.5]
        for each in written:
            limit = limits[each["percentile"]]
            assert (each["score"], each["model"]) == (limit.score, model.forest.version)


def test_a_file_says_what_it_is_and_what_it_was_made_with(tuned, tested):
    for content in (tuned, tested):
        assert next(iter(content)) == "description"
        assert "simulated" in content["description"]
        assert "1010 to 1012" in content["description"]
        assert "a trial" in content["description"]
        assert "real" in content["description"]
        assert content["seeds"] == [1010, 1011, 1012]
        assert content["packs_per_run"] == 250
        assert content["made_with"] == evaluate.made_with()
        text = evaluate.as_bytes(content).decode()
        assert text.endswith("}\n") and text.startswith('{\n "description"')
        assert "NaN" not in text and str(evaluate.ROOT) not in text
    trial = evaluate.description("tuning", range(2000, 2030))
    assert "2000 to 2029" in trial and "trial" not in trial


def test_the_bytes_do_not_depend_on_the_number_of_processes(tuned, tested, other_choice):
    assert evaluate.as_bytes(evaluate.tuning(SEEDS, SMALL, workers=1)) == evaluate.as_bytes(tuned)
    again = evaluate.testing(SEEDS, evaluate.as_bytes(other_choice), SMALL, workers=1)
    assert evaluate.as_bytes(again) == evaluate.as_bytes(tested)


def test_the_bytes_do_not_depend_on_the_order_of_sets():
    """Python orders sets of texts in another way in each process, unless told how."""
    program = (
        "import sys, evaluate, simulate; from dataclasses import replace;"
        "small = replace(simulate.load(), packs=60, copied_packs=0.5);"
        "tuned = evaluate.as_bytes(evaluate.tuning(range(1010, 1012), small));"
        "sys.stdout.buffer.write(tuned + evaluate.as_bytes("
        "evaluate.testing(range(1010, 1012), tuned, small)))"
    )
    # Two of them can agree by chance.
    started = [
        subprocess.Popen(
            [sys.executable, "-c", program],
            env=environment() | {"PYTHONHASHSEED": str(seed)},
            stdout=subprocess.PIPE,
        )
        for seed in range(1, 7)
    ]
    written = [each.communicate()[0] for each in started]
    assert not any(each.returncode for each in started)
    assert written[0] and set(written) == {written[0]}


def environment():
    return os.environ | {"PYTHONPATH": f"{ML}{os.pathsep}{ML.parent / 'backend'}"}


# --- The seeds ---


def test_only_the_seeds_of_the_plan_or_training_seeds_are_taken():
    assert evaluate.SEEDS == {"tuning": range(2000, 2030), "test": range(3000, 3030)}
    for purpose in ("tuning", "test"):
        assert evaluate.fixed_seeds(purpose) == evaluate.SEEDS[purpose]
        evaluate.check_seeds(purpose, evaluate.SEEDS[purpose])
        evaluate.check_seeds(purpose, [1000, 1099])
    for purpose, seeds in [
        ("tuning", range(2000, 2029)),
        ("tuning", range(2000, 2031)),
        ("tuning", range(2001, 2031)),
        ("tuning", range(3000, 3030)),
        ("tuning", [1000, 2000]),
        ("tuning", [999]),
        ("tuning", [1000, 1000]),
        ("tuning", []),
        ("test", range(2000, 2030)),
        ("test", range(3000, 3029)),
        ("test", range(3030, 3060)),
    ]:
        with pytest.raises(ValueError, match="seeds"):
            evaluate.check_seeds(purpose, seeds)


def test_the_working_out_refuses_other_seeds_before_it_simulates(tuned):
    with pytest.raises(ValueError, match="seeds"):
        evaluate.tuning(range(2000, 2003), SMALL)
    with pytest.raises(ValueError, match="seeds"):
        evaluate.testing(range(3000, 3003), evaluate.as_bytes(tuned), SMALL)


@pytest.mark.parametrize("purpose", ["tuning", "test"])
def test_another_number_of_seeds_in_the_settings_is_refused(monkeypatch, purpose):
    other = replace(SETTINGS, runs=SETTINGS.runs | {purpose: 29})
    monkeypatch.setattr(replay, "load", lambda: other)
    with pytest.raises(SystemExit, match="30 seeds"):
        evaluate.fixed_seeds(purpose)


def test_the_tests_cannot_simulate_a_kept_seed():
    for seed in (2000, 2099, 3000, 3099):
        with pytest.raises(AssertionError, match="wanted to simulate"):
            simulate.run(SMALL, seed)
    # Nor in the processes that the program starts.
    with pytest.raises(AssertionError, match="wanted to simulate"):
        evaluate.tuning(evaluate.SEEDS["tuning"], SMALL)


# --- test.json ---


def lists_of(part):
    """Every place of the file with "spread" and "runs"."""
    if isinstance(part, dict):
        if "spread" in part:
            yield part
        else:
            for each in part.values():
                yield from lists_of(each)
    elif isinstance(part, list):
        for each in part:
            yield from lists_of(each)


def test_every_mean_of_the_present_values_can_be_worked_out_again(tested):
    parts = list(lists_of(tested["results"]["present"])) + [tested["packs"]]
    assert len(parts) == 5 + 2 * 3 + 1
    for part in parts:
        assert list(part["runs"]) == list(part["spread"])
        for name, values in part["runs"].items():
            assert len(values) == len(SEEDS)
            known = [value for value in values if value is not None]
            spread = part["spread"][name]
            assert spread["runs"] == len(known)
            if known:
                assert spread["mean"] == pytest.approx(sum(known) / len(known))
                assert (spread["smallest"], spread["largest"]) == (min(known), max(known))
            else:
                assert spread["mean"] is None


def test_the_counts_of_every_run_are_there_for_all_else(tested):
    others = list(lists_of(tested["results"]["chosen"]))
    varied = [part for each in tested["variations"] for part in lists_of(each["results"])]
    assert (len(others), len(varied)) == (4 + 2 * 3, 6 * 5)
    for part in others + varied:
        assert list(part["runs"]) == ["tp", "fp", "tn", "fn"]
        assert list(part["spread"]) == list(tested["results"]["present"]["A"]["all"]["spread"]) or (
            "only_score.copied.up_to_210_days" in part["spread"]
        )


def test_the_counts_add_up_to_the_packs(tested):
    results = [(tested["packs"], tested["results"]["present"])]
    results += [(tested["packs"], tested["results"]["chosen"])]
    results += [(each["packs"], each["results"]) for each in tested["variations"]]
    for packs, systems in results:
        for part in lists_of(systems):
            runs = part["runs"]
            for number in range(len(SEEDS)):
                copied, honest = packs["runs"]["copied"][number], packs["runs"]["honest"][number]
                assert runs["tp"][number] + runs["fn"][number] == copied
                assert runs["fp"][number] + runs["tn"][number] == honest
                assert copied + honest == 250


def test_the_figures_are_those_of_measures(tested):
    """The present and the chosen values of E, all warnings and only some of them."""
    model = replay.load_model(True)
    runs = [simulate.run(SMALL, seed) for seed in SEEDS]
    peaks = [[replay.peaks(pack, model) for pack in packs] for packs in runs]
    limit = train.limits(model, [95])[95]
    for kind, values in (
        ("present", measures.Values(3, 4, 6, model.limit)),
        ("chosen", measures.Values(2, 3, 4, limit)),
    ):
        for severity, least in (("all", "LOW"), ("medium_or_above", "MEDIUM"), ("high", "HIGH")):
            figures = [
                measures.figures(
                    each, [measures.warned(pack, SYSTEMS["E"], values, least) for pack in each]
                )
                for each in peaks
            ]
            spread = tested["results"][kind]["E"][severity]["spread"]
            for name, found in {
                "tp": [each.counts.tp for each in figures],
                "precision": [each.counts.precision for each in figures],
                "recall_by_attack.LABEL_ONLY": [
                    each.recall_by_attack[simulate.LABEL_ONLY] for each in figures
                ],
                "recall_if_a_copy_was_checked": [
                    each.recall_if_a_copy_was_checked for each in figures
                ],
                "false_alarm_rate_if_checked": [
                    each.false_alarm_rate_if_checked for each in figures
                ],
                "packs_by_rule.R4.copied": [each.packs_by_rule["R4"][0] for each in figures],
                "packs_by_rule.R4.honest": [each.packs_by_rule["R4"][1] for each in figures],
                "by_luck": [each.by_luck for each in figures],
                "days": [each.days for each in figures],
                "checks_of_copies": [each.checks_of_copies for each in figures],
                "followed": [each.followed for each in figures],
                "first_in_list.20.copied": [each.first_in_list[20].copied for each in figures],
                "first_in_list.50.packs": [each.first_in_list[50].packs for each in figures],
                "first_in_list_without_score.20.copied": [
                    each.first_in_list_without_score[20].copied for each in figures
                ],
            }.items():
                expected = measures.spread(found)
                assert spread[name] == evaluate.asdict(expected), (kind, severity, name)


def test_warnings_of_a_severity_are_given_for_the_systems_of_the_plan(tested):
    present = tested["results"]["present"]
    assert {name: list(each) for name, each in present.items()} == {
        "A": ["all"],
        "B": ["all", "medium_or_above", "high"],
        "C": ["all"],
        "D": ["all", "medium_or_above", "high"],
        "E": ["all", "medium_or_above", "high"],
    }
    assert list(tested["results"]["chosen"]) == ["B", "C", "D", "E"]


def test_the_differences_are_worked_out_run_by_run(tested, other_choice):
    for kind in ("present", "chosen"):
        both = tested["differences"][kind]
        assert [(each["first"], each["second"]) for each in both] == [("E", "D"), ("C", "B")]
        for each in both:
            runs = [
                [
                    Counts(*numbers)
                    for numbers in zip(*(part["runs"][n] for n in evaluate.COUNTS), strict=True)
                ]
                for part in (tested["results"][kind][each[side]]["all"] for side in evaluate.SIDES)
            ]
            f1 = measures.difference(*([one.f1 for one in side] for side in runs))
            assert each["figures"]["f1"] == evaluate.asdict(f1)
            assert each["adds_to_f1"] == f1.above_zero
            copies = measures.difference(*([one.tp for one in side] for side in runs))
            assert each["figures"]["tp"] == evaluate.asdict(copies)
            assert {"fp", "precision", "recall", "false_alarm_rate"} < set(each["figures"])


def test_packs_that_only_the_score_found_are_the_difference_to_the_rules(tested):
    """E warns about the packs of D and about these. The same for C and B."""
    for score, rules in (("E", "D"), ("C", "B")):
        part, less = (tested["results"]["present"][name]["all"]["runs"] for name in (score, rules))
        for kind, count in (("copied", "tp"), ("honest", "fp")):
            groups = [part[f"only_score.{kind}.{group}"] for group in evaluate.SALE_AGES]
            assert [sum(each) for each in zip(*groups, strict=True)] == [
                more - fewer for more, fewer in zip(part[count], less[count], strict=True)
            ]
        assert not any(name.startswith("only_score") for name in less)


def test_the_age_of_the_sale_is_taken_at_the_first_warning():
    day = timedelta(days=1)
    age = evaluate.sale_age
    start = simulate.START
    assert age(start, start + 210 * day) == "up_to_210_days"
    assert age(start, start + 210 * day + timedelta(seconds=1)) == "above_210_days"
    assert age(start, start) == "up_to_210_days"
    # Nobody knew of a sale at that moment.
    assert age(None, start) == age(start + day, start) == "no_recorded_sale"
    # An honest buyer is done by then, but for a family member's scan within a day.
    assumed = simulate.load()
    longest = assumed.late_first_check_within_days + assumed.check_again_within_days
    assert longest == evaluate.SALE_AGE_DAYS


def test_luck_is_given_for_each_rule(tested):
    runs = tested["results"]["present"]["E"]["all"]["runs"]
    by_rule = [runs[f"by_luck_by_rule.{rule}"] for rule in replay.SEVERITY]
    for number, packs in enumerate(runs["by_luck"]):
        each = [values[number] for values in by_rule]
        assert max(each) <= packs <= sum(each)
    assert sum(runs["by_luck"]) > 0


def test_the_values_are_written_beside_the_results(tested, other_choice):
    assert tested["values"]["present"]["A"] == {}
    for name in "BCDE":
        for kind, source in (("present", other_choice), ("chosen", other_choice)):
            written = tested["values"][kind][name]
            assert written == source["systems"][name][kind]["values"]
    assert tested["tuning_sha256"] == evaluate.sha256(evaluate.as_bytes(other_choice))


# --- Variations ---


def test_one_assumption_is_changed_at_a_time(tested):
    assert [(each["assumption"], each["value"]) for each in tested["variations"]] == [
        ("copied_packs", 0.01),
        ("copied_packs", 0.10),
        ("buyers_who_check", 0.10),
        ("buyers_who_check", 0.60),
        ("LABEL_ONLY", 0.20),
        ("LABEL_ONLY", 0.80),
    ]
    before = simulate.FILE.read_bytes()
    assumed = simulate.load()
    fewer = evaluate.varied(assumed, "buyers_who_check", 0.1)
    assert fewer == replace(assumed, buyers_who_check=0.1)
    assert evaluate.varied(assumed, "copied_packs", 0.01) == replace(assumed, copied_packs=0.01)
    assert simulate.load() == assumed and simulate.FILE.read_bytes() == before


def test_the_other_attacks_keep_their_proportion():
    assumed = simulate.load()
    for share in (0.2, 0.8):
        changed = evaluate.varied(assumed, simulate.LABEL_ONLY, share)
        assert replace(changed, attacks=assumed.attacks) == assumed
        assert list(changed.attacks) == list(assumed.attacks)
        after, first = (
            changed.attacks[name]
            for name in (simulate.CODE_COPIED_AFTER_USE, simulate.COPY_CHECKED_FIRST)
        )
        assert changed.attacks[simulate.LABEL_ONLY] == share
        assert isclose(after, 2 * first) and isclose(share + after + first, 1)


def test_the_simulator_checks_the_changed_numbers():
    with pytest.raises(ValueError, match="no share"):
        evaluate.varied(SMALL, "copied_packs", 1.5)
    with pytest.raises(ValueError, match="no share"):
        evaluate.varied(SMALL, simulate.LABEL_ONLY, 1.5)


def test_a_variation_is_run_with_its_own_assumption(tested):
    [few] = [each for each in tested["variations"] if each["value"] == 0.01]
    assumed = replace(SMALL, copied_packs=0.01)
    assert few["packs"]["runs"]["copied"] == [
        sum(pack.copied for pack in simulate.run(assumed, seed)) for seed in SEEDS
    ]
    assert few["present"] == 0.2
    assert [each["first"] for each in few["differences"]] == ["E", "C"]


# --- The choice is read ---


def refused_choice(tuned, change):
    content = json.loads(json.dumps(tuned))
    change(content["systems"]["E"]["chosen"]["values"])
    with pytest.raises(ValueError):
        evaluate.testing(SEEDS, evaluate.as_bytes(content), SMALL)


def test_a_choice_that_was_never_tried_is_refused(tuned):
    refused_choice(tuned, lambda values: values.update(devices=7))
    refused_choice(tuned, lambda values: values.pop("devices"))
    refused_choice(tuned, lambda values: values["score_limit"].update(percentile=98))


def test_a_limit_that_is_not_that_of_its_percentile_is_refused(tuned):
    refused_choice(tuned, lambda values: values["score_limit"].update(score=0.5))
    refused_choice(tuned, lambda values: values["score_limit"].update(model="another"))


# --- Code and settings ---


def imports(file: Path) -> set[str]:
    """Every module that is named in an import, also within a function."""
    found = set()
    for node in ast.walk(ast.parse(file.read_text())):
        if isinstance(node, ast.Import):
            found |= {each.name for each in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            found |= {node.module} | {f"{node.module}.{each.name}" for each in node.names}
    return found


def test_every_file_that_decides_a_figure_is_listed():
    files = evaluate.deciding_files()
    assert files == sorted(files) and len(files) == len(set(files))
    own, others = set(), set()
    for name in files:
        if name.endswith(".py"):
            for module in imports(evaluate.ROOT / name):
                path = module.replace(".", "/")
                places = [f"ml/{path}.py", f"backend/{path}.py", f"backend/{path}/__init__.py"]
                found = [place for place in places if (evaluate.ROOT / place).is_file()]
                own |= set(found)
                top = module.split(".")[0]
                if not found and top not in sys.stdlib_module_names and top != "app":
                    others.add(top)
    assert own <= set(files)
    # What is read besides the code.
    for file in (simulate.FILE, replay.FILE, replay.SCAN_ONLY_MODEL, train.MODEL):
        assert str(file.resolve().relative_to(evaluate.ROOT)) in files
    distributions = {
        packages_distributions()[top][0] for top in others if top in packages_distributions()
    }
    assert distributions == set(evaluate.LIBRARIES)
    # A module that is made from others at run time would not be seen above.
    loaded = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, evaluate\n"
            "for m in list(sys.modules.values()): print(getattr(m, '__file__', None))",
        ],
        env=environment(),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split("\n")
    inside = {Path(name) for name in loaded if name.startswith(str(evaluate.ROOT))}
    here = {
        str(path.relative_to(evaluate.ROOT)) for path in inside if "site-packages" not in path.parts
    }
    assert here and here <= set(files)


def test_the_versions_are_those_that_run():
    versions = evaluate.made_with()["versions"]
    assert versions == {
        "python": ".".join(map(str, sys.version_info[:3])),
        "numpy": version("numpy"),
        "scikit-learn": version("scikit-learn"),
        "scipy": version("scipy"),
    }


# --- The commands, in a repository of their own ---


def git(folder, *arguments):
    settings = ["-c", "commit.gpgsign=false", "-c", "user.name=T", "-c", "user.email=t@example.org"]
    subprocess.run(["git", *settings, *arguments], cwd=folder, check=True, capture_output=True)


@pytest.fixture
def repository(tmp_path, monkeypatch):
    """A small copy with all files that decide. The commands run in it with two training seeds."""
    for name in evaluate.deciding_files():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(evaluate.ROOT / name, tmp_path / name)
    (tmp_path / "README.md").write_text("one\n")
    (tmp_path / ".gitignore").write_text("__pycache__/\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "code")
    monkeypatch.setattr(evaluate, "ROOT", tmp_path)
    monkeypatch.setattr(evaluate, "fixed_seeds", lambda purpose: range(1010, 1012))
    real = simulate.load()
    monkeypatch.setattr(simulate, "load", lambda: replace(real, packs=60, copied_packs=0.5))
    # The limits need the real packs of the training.
    limits = {sees: train_limits(real, sees) for sees in (True, False)}
    monkeypatch.setattr(train, "limits", lambda model, tried: limits[model.sees_codes])
    return tmp_path


def train_limits(assumed, sees_codes):
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(simulate, "load", lambda: assumed)
        model = replay.load_model(sees_codes)
        return train.limits(model, SETTINGS.values["score_percentile"].tried)


@pytest.fixture
def chosen(repository):
    """With a committed choice."""
    evaluate.main(["tune"])
    git(repository, "add", ".")
    git(repository, "commit", "-qm", "choice")
    return repository


def state(folder):
    return {
        path: (path.read_bytes(), path.stat().st_mtime_ns)
        for path in sorted(folder.rglob("*"))
        if path.is_file() and ".git" not in path.parts
    }


def refusal(*arguments) -> str:
    with pytest.raises(SystemExit) as refused:
        evaluate.main(list(arguments))
    assert isinstance(refused.value.code, str)
    return refused.value.code


@pytest.fixture
def nothing_is_worked_out(monkeypatch):
    def fail(*_):
        pytest.fail("a pack was simulated")

    monkeypatch.setattr(simulate, "run", fail)


def test_tune_and_test_write_their_files_and_check_finds_them_equal(chosen, capsys):
    evaluate.main(["test"])
    assert json.loads((chosen / evaluate.TEST).read_text())["seeds"] == [1010, 1011]
    before = state(chosen)
    capsys.readouterr()
    evaluate.main(["tune", "--check"])
    # Before the results are committed, too.
    evaluate.main(["test", "--check"])
    assert "same" in capsys.readouterr().out
    assert state(chosen) == before


def test_check_still_works_on_a_later_commit(chosen):
    evaluate.main(["test"])
    (chosen / "README.md").write_text("two\n")
    git(chosen, "add", ".")
    git(chosen, "commit", "-qm", "results and other work")
    evaluate.main(["tune", "--check"])
    evaluate.main(["test", "--check"])


@pytest.mark.parametrize("name", ["tune", "test"])
def test_check_fails_if_one_byte_differs(chosen, name):
    evaluate.main(["test"])
    file = chosen / {"tune": evaluate.TUNING, "test": evaluate.TEST}[name]
    right = file.read_bytes()
    place = right.index(b'"mean') + right[right.index(b'"mean') :].index(b"0.") + 3
    digit = b"1" if right[place : place + 1] != b"1" else b"2"
    for wrong in (right[:place] + digit + right[place + 1 :], right + b" ", b"{", right[:-1]):
        file.write_bytes(wrong)
        before = state(chosen)
        assert "is not what the program gives now" in refusal(name, "--check")
        assert state(chosen) == before


def test_check_says_which_part_differs(chosen):
    file = chosen / evaluate.TUNING
    content = json.loads(file.read_text())
    content["systems"]["D"]["chosen"]["mean_f1"] = 0.123
    del content["made_with"]["versions"]["scipy"]
    content["seeds"].append(1012)
    file.write_bytes(evaluate.as_bytes(content))
    message = refusal("tune", "--check")
    for part in ("systems.D.chosen.mean_f1", "made_with.versions.scipy", "seeds"):
        assert part in message
    assert "systems.E" not in message
    evaluate.main(["tune"])
    file.write_bytes(file.read_bytes().replace(b"\n", b"\r\n"))
    assert "line ends" in refusal("tune", "--check")


def test_check_without_a_file_says_what_to_do(repository, nothing_is_worked_out):
    assert "evaluate tune" in refusal("tune", "--check")
    assert not (repository / evaluate.TUNING).exists()


def test_test_check_without_a_file_says_what_to_do(chosen, nothing_is_worked_out):
    assert "evaluate test" in refusal("test", "--check")


CHECKS = [("test",), ("test", "--check")]


@pytest.mark.parametrize("arguments", CHECKS)
def test_a_missing_choice_is_refused(repository, nothing_is_worked_out, arguments):
    assert "app.sh evaluate tune" in refusal(*arguments)


@pytest.mark.parametrize("arguments", CHECKS)
def test_a_choice_that_is_not_committed_is_refused(repository, monkeypatch, arguments):
    evaluate.main(["tune"])
    (repository / evaluate.TEST).write_text("{}\n")
    monkeypatch.setattr(simulate, "run", None)
    assert "commit" in refusal(*arguments)
    git(repository, "add", evaluate.TUNING)
    assert "commit" in refusal(*arguments)


@pytest.mark.parametrize("arguments", CHECKS)
def test_a_choice_that_was_changed_after_its_commit_is_refused(chosen, monkeypatch, arguments):
    file = chosen / evaluate.TUNING
    file.write_bytes(file.read_bytes() + b"\n")
    monkeypatch.setattr(simulate, "run", None)
    assert evaluate.TUNING in refusal(*arguments)
    # Git can be told not to look at a file.
    git(chosen, "update-index", "--assume-unchanged", evaluate.TUNING)
    assert evaluate.TUNING in refusal(*arguments)


@pytest.mark.parametrize("arguments", CHECKS)
@pytest.mark.parametrize("change", ["changed", "staged", "untracked", "deleted", "renamed"])
def test_changes_in_the_working_tree_are_refused(chosen, monkeypatch, arguments, change):
    evaluate.main(["test"])
    git(chosen, "add", ".")
    git(chosen, "commit", "-qm", "results")
    monkeypatch.setattr(simulate, "run", None)
    readme = chosen / "README.md"
    named = "README.md"
    if change in ("changed", "staged"):
        readme.write_text("two\n")
    if change == "staged":
        git(chosen, "add", ".")
    if change == "deleted":
        readme.unlink()
    if change == "renamed":
        git(chosen, "mv", "README.md", "OTHER.md")
        named = "OTHER.md"
    if change == "untracked":
        named = "ml/statistics.py"  # would be taken in place of Python's own
        (chosen / named).write_text("")
        git(chosen, "config", "status.showUntrackedFiles", "no")
    before = state(chosen)
    message = refusal(*arguments)
    assert named in message and "Commit" in message
    assert state(chosen) == before


def test_results_that_are_not_committed_are_not_written_over(chosen, monkeypatch):
    evaluate.main(["test"])
    monkeypatch.setattr(simulate, "run", None)
    assert evaluate.TEST in refusal("test")


def test_the_check_does_not_mind_other_results_that_are_not_committed(chosen):
    evaluate.main(["test"])
    (chosen / evaluate.TEST).with_name("tables.md").write_text("tables\n")
    evaluate.main(["test", "--check"])


@pytest.mark.parametrize("arguments", CHECKS)
@pytest.mark.parametrize(
    "name",
    [
        "ml/measures.py",
        "ml/evaluate.py",
        "ml/evaluation.toml",
        "ml/assumptions.toml",
        "ml/scan-only-model.json",
        "backend/app/detection/rules.py",
        "backend/app/detection/model.json",
    ],
)
def test_a_choice_made_with_other_code_is_refused(chosen, monkeypatch, arguments, name):
    with (chosen / name).open("a") as file:
        file.write("\n")
    git(chosen, "commit", "-qam", "other code")
    monkeypatch.setattr(simulate, "run", None)
    message = refusal(*arguments)
    assert name in message and "app.sh evaluate tune" in message


@pytest.mark.parametrize("arguments", CHECKS)
def test_a_choice_made_with_other_versions_is_refused(chosen, monkeypatch, arguments):
    monkeypatch.setattr(simulate, "run", None)
    real = evaluate.version
    monkeypatch.setattr(evaluate, "version", lambda name: "0" if name == "scipy" else real(name))
    message = refusal(*arguments)
    assert "scipy" in message and "numpy" not in message


def test_a_new_file_beside_the_rules_is_other_code(chosen, monkeypatch):
    (chosen / "backend/app/detection/more.py").write_text("")
    git(chosen, "add", ".")
    git(chosen, "commit", "-qm", "more")
    monkeypatch.setattr(simulate, "run", None)
    assert "more.py" in refusal("test")


def test_other_files_may_change_after_the_choice(chosen):
    (chosen / "ml/tables.py").write_text("")
    git(chosen, "add", ".")
    git(chosen, "commit", "-qm", "tables")
    evaluate.main(["test"])


def test_without_git_test_says_so(chosen, monkeypatch):
    monkeypatch.setenv("PATH", "")
    assert "git is missing" in refusal("test")


# --- The command line ---


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["all"],
        ["--check"],
        ["--check", "tune"],
        ["tune", "--seeds"],
        ["tune", "2000"],
        ["test", "--check", "--check"],
        ["tune", ""],
    ],
)
def test_anything_else_shows_the_usage(nothing_is_worked_out, arguments):
    assert "usage" in refusal(*arguments)
    script = ML.parent / "app.sh"
    ran = subprocess.run(["bash", script, "evaluate", *arguments], capture_output=True, text=True)
    assert ran.returncode == 2 and "evaluate tune|test|tables [--check]" in ran.stderr


def test_tables_do_not_exist_yet_or_are_made_by_their_own_module(monkeypatch):
    monkeypatch.setattr(evaluate, "find_spec", lambda name: None)
    assert "do not exist yet" in refusal("tables")
    asked = []

    class Tables:
        write = staticmethod(asked.append)

    monkeypatch.setattr(evaluate, "find_spec", lambda name: name == "tables")
    monkeypatch.setitem(sys.modules, "tables", Tables)
    evaluate.main(["tables"])
    evaluate.main(["tables", "--check"])
    assert asked == [False, True]
