"""tables.md: every number is that of the two files, and every sentence is right for whatever the
numbers are. The numbers here come from training seeds or are made up, and are no result."""

import json
import re
from dataclasses import asdict, replace
from statistics import fmean, stdev

import pytest

import charts
import evaluate
import measures
import replay
import simulate
import tables
from app.detection.rules import judge
from charts import Chart
from tables import Results

LABEL = "Label copied, code not known"
USED = "Label and code copied after use"
FIRST = "Label and code copied, a copy checked first"


@pytest.fixture
def files(trial_files):
    """The contents of both files, to be changed by a test."""
    return [json.loads(each) for each in trial_files]


@pytest.fixture(scope="session")
def stored():
    """Both files of the results as they are. Their seeds are used up: nothing is chosen or
    simulated here any more."""
    return [(evaluate.ROOT / name).read_bytes() for name in (evaluate.TUNING, evaluate.TEST)]


@pytest.fixture
def results(stored):
    """The contents of the results, to be changed by a test."""
    return [json.loads(each) for each in stored]


def as_files(tuned, tested):
    """With the hash that belongs to the choice."""
    tuned = evaluate.as_bytes(tuned)
    return tuned, evaluate.as_bytes(tested | {"tuning_sha256": evaluate.sha256(tuned)})


def text_of(tuned, tested):
    return "\n\n".join(tables.page(Results(*as_files(tuned, tested))))


def sections(text):
    """What stands below each heading, by the heading."""
    parts = re.split(r"^#+ (.*)$", text, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def section(text, start):
    [found] = [
        body for title, body in sections(text).items() if title.split(": ", 1)[-1].startswith(start)
    ]
    return found


def cells(line):
    return [cell.strip() for cell in line.strip("|").split("|")]


def rows(body, number=0):
    """The cells of a table, without its head."""
    found = re.findall(r"(?:^\|.*\n?)+", body, flags=re.M)[number]
    return [cells(line) for line in found.splitlines()[2:]]


def put(part, name, values):
    """Another value for each run, and the spread that belongs to it."""
    part["each_run"][name] = values
    part["spread"][name] = asdict(measures.spread(values))


def f1_interval(tested, low, high, pair=0, kind="present"):
    difference = tested["differences"][kind][pair]
    mean = None if low is None else (low + high) / 2
    difference["figures"]["f1"] |= {"low": low, "high": high, "mean": mean}
    difference["adds_to_f1"] = low is not None and low > 0
    return difference


# --- Headings ---


def test_every_heading_of_a_trial_says_so(trial_files):
    titles = sections(text_of(*map(json.loads, trial_files)))
    assert len(titles) > 15
    for title in titles:
        assert title.startswith("TRIAL, no result: ") and "simulated" in title
        assert (
            "seeds 1010 to 1012, 3 runs" in title or "tuning seeds 2000 to 2029, 30 runs" in title
        )


def test_the_headings_of_the_test_seeds_name_them_and_are_no_trial(results):
    tuned, tested = results
    text = text_of(tuned, tested)
    assert "trial" not in text.lower()
    titles = list(sections(text))
    assert sum("seeds 3000 to 3029, 30 runs" in title for title in titles) == len(titles) - 1
    tuned["seeds"] = [1010]
    assert all(title.startswith("TRIAL") for title in sections(text_of(tuned, tested)))


def test_each_table_has_its_own_heading_or_explains_the_next(files):
    for title, body in sections(text_of(*files)).items():
        found = re.findall(r"(?:^\|.*\n?)+", body, flags=re.M)
        assert len(found) <= (2 if "By rule" in title else 1), title
        for each in found:
            assert len({line.count("|") for line in each.splitlines()}) == 1


def test_it_starts_with_what_was_measured_and_what_it_does_not_show(files):
    titles = [title.split(": ", 1)[1] for title in sections(text_of(*files))]
    assert titles[1].startswith("What was measured")
    assert titles[2].startswith("What this does not show")
    assert titles[3].startswith("Main results")
    assert "not the accuracy of MediShield in the real world" in text_of(*files)


# --- Numbers ---


def test_the_main_table_has_the_numbers_of_the_file(files):
    body = section(text_of(*files), "Main results, with")
    present = files[1]["results"]["present"]
    for row, system in zip(rows(body), "ABCDE", strict=True):
        assert row[0].startswith(system + ": ")
        for cell, name in zip(row[1:], tables.MAIN, strict=True):
            spread = present[system]["all"]["spread"][name]
            digits = 1 if name in evaluate.COUNTS else 3
            if spread["mean"] is None:
                assert cell == "none"
            elif spread["mean"] == 0 or spread["mean"] >= 0.0005:
                assert cell.split(" ± ")[0] == f"{spread['mean']:.{digits}f}"


# A number that stands nowhere else: the section, the system, the figure and its place in the file,
# and the head of its column.
MARKS = [
    ("Main results, with", "D", "all", "recall", 0.4321, "0.432", "Recall"),
    ("Main results, with", "D", "all", "tn", 432.1, "432.1", "TN"),
    ("Main results: smallest", "D", "all", "tp", 4321, "4321 to 4321", "TP"),
    ("Recall by kind", "E", "all", "recall_by_attack.LABEL_ONLY", 0.4321, "0.432", LABEL),
    ("Recall by kind", "E", "all", "recall_by_attack.CODE_COPIED_AFTER_USE", 0.4321, "0.432", USED),
    ("Recall by kind", "E", "all", "recall_by_attack.COPY_CHECKED_FIRST", 0.4321, "0.432", FIRST),
    ("Checked packs only", "C", "all", "recall_if_a_copy_was_checked", 0.4321, "0.432", "Recall"),
    (
        *("Checked packs only", "C", "all", "false_alarm_rate_if_checked"),
        *(0.4321, "0.432", "False alarm rate"),
    ),
    ("By severity", "D", "high", "precision", 0.4321, "0.432", "Precision"),
    ("By severity", "E", "medium_or_above", "fp", 432.1, "432.1", "FP"),
    ("By rule", "D", "all", "packs_by_rule.R6.honest", 432.1, "432.1", "Honest packs"),
    ("By rule", "D", "all", "packs_by_rule.R6.copied", 432.1, "432.1", "Copied packs"),
    (
        *("By rule", "E", "all", "only_this_rule.SCORE.honest"),
        *(432.1, "432.1", "Only this rule: honest packs"),
    ),
    (
        "Warnings that were right by luck",
        "D",
        "all",
        "by_luck",
        432.1,
        "432.1",
        "Of these, by luck",
    ),
    ("Delay", "D", "all", "days", 432.1, "432.1", "Days, mean"),
    ("Delay", "D", "all", "days_median", 432.1, "432.1", "Days, median"),
    ("Delay", "D", "all", "checks_of_copies", 432.1, "432.1", "Checks of copies, mean"),
    ("Delay", "D", "all", "fn", 432.1, "432.1", "Left out: never found (FN)"),
    ("Copied packs at the top", "E", "all", "first_in_list.20.copied", 432.1, "432.1", "First 20"),
    (
        *("Copied packs at the top", "E", "all", "first_in_list_without_score.50.copied"),
        *(432.1, "432.1", "First 50"),
    ),
    (
        "Packs that only",
        "C",
        "all",
        "only_score.copied.up_to_210_days",
        432.1,
        "432.1",
        "Up to 210",
    ),
    (
        "Packs that only",
        "E",
        "all",
        "only_score.honest.above_210_days",
        432.1,
        "432.1",
        "Above 210",
    ),
    (
        "Packs that only",
        "E",
        "all",
        "only_score.honest.no_recorded_sale",
        432.1,
        "432.1",
        "No sale",
    ),
    (
        "Packs that only",
        "E",
        "all",
        "only_score.copied.by_luck",
        432.1,
        "432.1",
        "Of these, by luck",
    ),
    ("Packs that only", "E", "all", "only_this_rule.SCORE.copied", 432.1, "432.1", "All"),
]


@pytest.mark.parametrize(("start", "system", "severity", "name", "value", "shown", "column"), MARKS)
def test_each_figure_stands_in_its_table_its_row_and_its_column(
    files, start, system, severity, name, value, shown, column
):
    tuned, tested = files
    assert shown not in section(text_of(*files), start)
    put(tested["results"]["present"][system][severity], name, [value] * 3)
    body = section(text_of(tuned, tested), start)
    lines = [line for line in body.splitlines() if shown in line]
    assert len(lines) == 1 and lines[0].startswith(f"| {system}: ")
    place = next(n for n, cell in enumerate(cells(lines[0])) if shown in cell)
    [head] = [line for line in body.splitlines() if line.startswith("| System") and column in line]
    assert cells(head)[place].startswith(column)
    if start == "Packs that only":
        assert cells(lines[0])[1] == ("Copied" if ".copied" in name else "Honest")


def test_severity_and_order_of_a_row(files):
    tuned, tested = files
    put(tested["results"]["present"]["E"]["high"], "tp", [432.1] * 3)
    put(tested["results"]["present"]["E"]["all"], "first_in_list.20.copied", [543.2] * 3)
    text = text_of(tuned, tested)
    [line] = [each for each in rows(section(text, "By severity")) if "432.1" in each[2]]
    assert line[1] == "High"
    [line] = [each for each in rows(section(text, "Copied packs at")) if "543.2" in each[3]]
    assert line[1] == "Severity, score, last time"


def test_the_smallest_and_largest_run(files):
    tuned, tested = files
    put(tested["results"]["present"]["B"]["all"], "tp", [31, 77, 50])
    assert rows(section(text_of(tuned, tested), "Main results: smallest"))[1][1] == "31 to 77"


def test_packs_that_are_left_out_of_the_delay_are_counted_run_by_run(files):
    tuned, tested = files
    part = tested["results"]["present"]["D"]["all"]
    put(part, "tp", [30, 40, 50])
    put(part, "followed", [30, 38, 46])
    row = rows(section(text_of(tuned, tested), "Delay"))[3]
    assert row[-1] == "2.0 ± 2.0"


def test_a_list_that_is_shorter_says_so(files):
    tuned, tested = files
    part = tested["results"]["present"]["B"]["all"]
    put(part, "first_in_list_without_score.10.copied", [7, 7, 7])
    put(part, "first_in_list_without_score.10.packs", [8, 9, 10])
    put(part, "first_in_list_without_score.20.copied", [15, 15, 15])
    put(part, "first_in_list_without_score.20.packs", [20, 20, 20])
    short, full = both_pages((tuned, tested))
    row = rows(section(short, "Copied packs at the top"))[0]
    assert row[2:4] == ["7.0 ± 0.0 of 9.0", "15.0 ± 0.0"]
    row = rows(section(full, "Copied packs at the top"))[0]
    assert row[2:4] == ["7.0 ± 0.0 [7 to 7] of 9.0", "15.0 ± 0.0 [15 to 15]"]


def test_with_and_without_the_score_are_two_rows_only_where_there_is_one(files):
    found = rows(section(text_of(*files), "Copied packs at the top"))
    assert [(row[0][0], "score" in row[1]) for row in found] == [
        ("B", False),
        ("C", True),
        ("C", False),
        ("D", False),
        ("E", True),
        ("E", False),
    ]


def test_runs_without_a_value_are_named_and_never_0(files):
    tuned, tested = files
    put(tested["results"]["present"]["B"]["all"], "precision", [None, 0.5, 0.7])
    body = section(text_of(tuned, tested), "Main results, with")
    assert rows(body)[0][5] == "none"
    assert rows(body)[1][5] == "0.600 ± 0.141 (2 runs)"
    assert "“None” means" in body
    put(tested["results"]["present"]["B"]["all"], "precision", [None, None, 0.7])
    assert rows(section(text_of(tuned, tested), "Main results, with"))[1][5] == "0.700 (1 run)"
    assert "“None” means" not in section(text_of(tuned, tested), "Warnings that were right by luck")


@pytest.mark.parametrize(
    ("value", "digits", "text"),
    [
        (None, 3, "none"),
        (0, 1, "0.0"),
        (0.0, 3, "0.000"),
        (0.25, 3, "0.250"),
        (0.00042, 3, "0.0004"),
        (0.00002, 3, "0.00002"),
        (0.04, 1, "0.04"),
        (1, 3, "1.000"),
        (1.0, 3, "1.000"),
        (0.9994, 3, "0.999"),
        (0.9997, 3, "0.9997"),
        (0.99998, 3, "0.99998"),
        (0.97, 1, "1.0"),
        (1899.33, 1, "1899.3"),
    ],
)
def test_no_share_reads_as_0_or_1_that_is_not(value, digits, text):
    assert tables.number(value, digits) == text


@pytest.mark.parametrize(
    ("value", "text"), [(0, "0.000"), (-0.0, "0.000"), (0.0123, "+0.012"), (-0.00012, "−0.0001")]
)
def test_a_difference_shows_its_side_of_0(value, text):
    assert tables.signed(value, 3) == text


# --- What the score adds ---

SIDES = [
    (0.01, 0.03, "above", "the score adds to F1", "lies wholly above 0"),
    (0.00001, 0.03, "above", "the score adds to F1", "lies wholly above 0"),
    (-0.03, -0.01, "below", "the score does not add to F1, but lowers it", "lies wholly below 0"),
    (-0.01, 0.02, "around", "it is not shown that the score adds to F1, nor that", "includes 0"),
    (0.0, 0.02, "around", "it is not shown that the score adds to F1, nor that", "includes 0"),
    (-0.02, 0.0, "around", "it is not shown that the score adds to F1, nor that", "includes 0"),
    (0.0, 0.0, "around", "it is not shown that the score adds to F1, nor that", "includes 0"),
    (None, None, "unknown", "there are too few runs", ""),
]


@pytest.mark.parametrize(("low", "high", "side", "said", "why"), SIDES)
@pytest.mark.parametrize("pair", [0, 1])
def test_the_answer_follows_from_the_interval(files, low, high, side, said, why, pair):
    tuned, tested = files
    f1_interval(tested, 0.5, 0.6, pair=1 - pair)
    f1_interval(tested, low, high, pair)
    body = section(text_of(tuned, tested), "Does the score add anything?")
    start = ("**E against D: ", "**C against B: ")[pair]
    [sentence] = [line for line in body.splitlines() if line.startswith(start)]
    assert sentence.removeprefix(start).startswith(said) and why in sentence
    assert sentence.count("wholly") == (side in ("above", "below"))


@pytest.mark.parametrize(
    ("low", "high", "said"),
    [
        (0.01, 0.03, "E has the higher F1"),
        (-0.03, -0.01, "E has the lower F1"),
        (-0.01, 0.01, "no difference in F1 is shown"),
        (None, None, "too few runs"),
    ],
)
def test_with_chosen_values_nothing_is_said_of_the_score_alone(files, low, high, said):
    tuned, tested = files
    f1_interval(tested, low, high, kind="chosen")
    body = section(text_of(tuned, tested), "The same differences")
    [sentence] = [line for line in body.splitlines() if line.startswith("**E against D: ")]
    assert said in sentence and "the score adds" not in sentence


def test_other_limits_in_the_chosen_values_are_named(files):
    tuned, tested = files
    chosen = tested["values"]["chosen"]
    chosen["D"] |= {"wrong_codes": 2, "devices": 4, "scans": 8}
    chosen["E"] |= {"wrong_codes": 2, "devices": 3, "scans": 5}
    body = section(text_of(tuned, tested), "The same differences")
    assert "differ in a limit (R4: devices and R5: scans)" in body
    chosen["E"] |= {"devices": 4, "scans": 8}
    chosen["C"] |= chosen["B"]
    body = section(text_of(tuned, tested), "The same differences")
    assert "differ in a limit" not in body and body.count("the score alone") == 2


@pytest.mark.parametrize(
    ("found", "alarms", "said"),
    [
        (
            1.24,
            6.3,
            "E found 1.2 more copied packs in a run than D, and warned about 6.3 more honest",
        ),
        (0, 0, "E found as many copied packs in a run as D, and warned about as many honest packs"),
        (
            -1.24,
            -0.03,
            "E found 1.2 fewer copied packs in a run than D, and warned about 0.03 fewer",
        ),
    ],
)
def test_extra_copies_and_extra_false_alarms(files, found, alarms, said):
    tuned, tested = files
    figures = tested["differences"]["present"][0]["figures"]
    figures["tp"]["mean"], figures["fp"]["mean"] = found, alarms
    assert said in section(text_of(tuned, tested), "Does the score add anything?")


def test_the_table_of_differences(files):
    tuned, tested = files
    figures = f1_interval(tested, -0.03, 0.01)["figures"]
    figures["tp"] |= {"mean": 2, "low": 1, "high": 3}
    figures["fp"] |= {"mean": 9, "low": 8, "high": 10}
    figures["f1"]["runs"] = 2
    body = section(text_of(tuned, tested), "Does the score add anything?")
    assert rows(body)[0] == [
        "E minus D",
        "−0.010 (−0.030 to +0.010)",
        "+2.0 (+1.0 to +3.0)",
        "+9.0 (+8.0 to +10.0)",
    ]
    assert "Runs in which F1 has a value for both: E minus D: 2 of 3." in body


def test_a_file_that_contradicts_itself_is_refused(files):
    tuned, tested = files
    f1_interval(tested, 0.01, 0.02)["adds_to_f1"] = False
    with pytest.raises(SystemExit, match="contradicts"):
        text_of(tuned, tested)


# --- Values and variations ---


def test_values_at_an_edge_of_what_was_tried_are_named(files):
    tuned, tested = files
    text = section(text_of(tuned, tested), "How the values were chosen")
    assert "E, R3: wrong codes 2 (lowest)" in text and "E, R5: scans 8 (highest)" in text
    assert "R4: devices 3 (" not in text
    middle = {"wrong_codes": 3, "devices": 3, "scans": 5}
    for system in tuned["systems"].values():
        values = system["chosen"]["values"]
        values |= {name: number for name, number in middle.items() if name in values}
        if "score_limit" in values:
            values["score_limit"]["percentile"] = 95
    text = section(text_of(tuned, tested), "How the values were chosen")
    assert "No chosen value is the lowest or the highest" in text and "At an edge" not in text


def test_present_beside_chosen_values(files):
    tuned, tested = files
    put(tested["results"]["chosen"]["D"]["all"], "f1", [0.4321] * 3)
    put(tested["results"]["present"]["D"]["all"], "f1", [0.1234] * 3)
    found = rows(section(text_of(tuned, tested), "Present and chosen"))
    assert [row[6] for row in found if row[0][0] == "D"] == ["0.123 ± 0.000", "0.432 ± 0.000"]
    assert [row[1] for row in found] == ["Present", "Chosen"] * 4


def test_variations_stand_in_order_with_the_present_one_from_the_main_result(files):
    tuned, tested = files
    put(tested["results"]["present"]["D"]["all"], "f1", [0.1234] * 3)
    put(tested["variations"][1]["results"]["D"]["all"], "f1", [0.4321] * 3)
    found = rows(section(text_of(tuned, tested), "F1 under other"))
    # The present share of copied packs is that of the small runs here.
    assert [row[1] for row in found[:3]] == ["1 %", "10 %", "20 % (present)"]
    assert [row[1] for row in found[3:6]] == ["10 %", "30 % (present)", "60 %"]
    assert [row[1] for row in found[6:]] == ["20 %", "40 % (present)", "80 %"]
    assert [n for n, row in enumerate(found) if row[5] == "0.123 ± 0.000"] == [2, 4, 7]
    assert found[1][5] == "0.432 ± 0.000"


def test_the_answer_for_each_variation(files):
    tuned, tested = files
    for (low, high), each in zip(
        [(0.1, 0.2), (-0.2, -0.1), (-0.1, 0.1)], tested["variations"], strict=False
    ):
        each["differences"][1]["figures"]["f1"] |= {"low": low, "high": high}
        each["differences"][1]["adds_to_f1"] = low > 0
    found = rows(section(text_of(tuned, tested), "Does the score add to F1 under"))
    assert [found[n][3].split("): ")[1] for n in (0, 1, 3)] == [
        "adds to F1",
        "lowers F1",
        "not shown",
    ]


@pytest.mark.parametrize(
    "said",
    [
        "C and E know the time of the sale through their score",
        "always recorded at once",
        "New evidence for a warning that was already open counts as well",
        "no other rule of the same system",
    ],
)
def test_what_a_reader_must_know_stands_there(files, said):
    assert said in text_of(*files)


# --- Each table alone ---


def test_the_words_of_the_reader_belong_to_the_names_in_the_files():
    assert tables.ATTACKS == {
        "LABEL_ONLY": LABEL,
        "CODE_COPIED_AFTER_USE": USED,
        "COPY_CHECKED_FIRST": FIRST,
    }
    for name, (kind, warned) in {
        "tp": ("copied packs", "with a warning"),
        "fp": ("honest packs", "with a warning, which are false alarms"),
        "tn": ("honest packs", "without a warning"),
        "fn": ("copied packs", "without a warning"),
    }.items():
        text = tables.COUNTED[name]
        assert text.startswith(f"{name.upper()}: {kind}") and text.endswith(f"{warned}.")
    signs = {
        "R1": ("again", "again"),
        "R2": ("no sale is recorded", "without a recorded sale"),
        "R3": ("wrong codes", "wrong codes"),
        "R4": ("devices", "devices"),
        "R5": ("scans in 10 minutes", "scans"),
        "R6": ("after the code was used", "after the use"),
    }
    for rule, (long, short) in signs.items():
        assert long in tables.RULES[rule] and short in tables.SHORT[rule]


def test_the_introduction_has_the_right_counts(files):
    tuned, tested = files
    names = ("copied", "honest", "copied_with_a_checked_copy", "honest_and_checked")
    for number, name in enumerate(names, 1):
        put(tested["packs"], name, [number * 111.1] * 3)
    for number, attack in enumerate(tables.ATTACKS, 5):
        put(tested["packs"], f"copied_by_attack.{attack}", [number * 111.1] * 3)
    text = text_of(tuned, tested)
    body = section(text, "What was measured")
    assert "111.1 of them were copied" in body and "a copy of 333.3 of these" in body
    assert "Of the 222.2 packs without copies" in body and "444.4 were checked" in body
    body = section(text, "Recall by kind")
    for shown, title in (("555.5", LABEL), ("666.6", USED), ("777.7", FIRST)):
        assert f"{shown} packs for “{title}”" in body
    assert [row[2] for row in rows(section(text, "What was measured"))] == ["no"] * 3 + ["yes"] * 2


def test_the_limits_of_the_rules_are_the_present_ones(files):
    tuned, tested = files
    tested["values"]["present"]["E"] |= {"wrong_codes": 11, "devices": 12, "scans": 13}
    tested["values"]["chosen"]["E"] |= {"wrong_codes": 21, "devices": 22, "scans": 23}
    found = dict(rows(section(text_of(tuned, tested), "By rule")))
    assert found["R3"].startswith("11 or more") and found["R4"].startswith("12 or more")
    assert found["R5"].startswith("13 or more")


def test_the_severities_from_the_highest_on_with_the_names_of_the_rules(files):
    body = section(text_of(*files), "By severity")
    places = [body.index(part) for part in ("High: R1 (", "R2 (", "Medium: R3 (", "Low: R5 (")]
    assert places == sorted(places)


def test_each_row_of_the_tuning_table_has_its_own_numbers(files):
    tuned, tested = files
    system = tuned["systems"]["D"]
    system["present"] |= {"mean_f1": 0.1234}
    system["present"]["values"] |= {"wrong_codes": 3, "devices": 4, "scans": 6}
    system["chosen"] |= {"mean_f1": 0.5678}
    system["chosen"]["values"] |= {"wrong_codes": 5, "devices": 2, "scans": 3}
    found = rows(section(text_of(tuned, tested), "How the values were chosen"))
    assert [row[1:] for row in found if row[0].startswith("D")] == [
        ["Present", "3", "4", "6", "–", "0.123"],
        ["Chosen", "5", "2", "3", "–", "0.568"],
    ]


def both_pages(files):
    results = Results(*as_files(*files))
    return ["\n\n".join(page(results)) for page in (tables.page, tables.details)]


def test_every_table_explains_its_signs_and_what_is_better(files):
    for text in both_pages(files):
        for title, body in sections(text).items():
            if "±" in "".join(line for line in body.splitlines() if line.startswith("|")):
                assert "standard deviation" in body, title
            for word in ("Precision", "Recall", "F1", "False alarm rate"):
                heads = [line for line in body.splitlines() if line.startswith("| System")]
                if any(f"| {word} |" in head for head in heads) or f": {word} under" in title:
                    better = "Lower is better" if "False" in word else "Higher is better"
                    assert better in body, title
            for name in ("TP", "FP", "TN", "FN"):
                if f"| {name} |" in body:
                    assert re.search(rf"{name}: |{name} and FN: ", body), (title, name)


def test_no_place_for_a_number_is_left_open(files):
    for text in both_pages(files):
        assert not re.search(r"[{}]|\bNone\b(?!”)", text)
    versions = files[1]["made_with"]["versions"]
    assert f"python {versions['python']}, numpy {versions['numpy']}" in both_pages(files)[0]


def test_rounded_sums_and_many_intervals_are_explained(files):
    text = text_of(*files)
    assert "Means are rounded, so" in section(text, "What was measured")
    assert "one in twenty" in section(text, "Does the score add to F1 under")


# --- What favours a system ---


def test_the_text_on_the_score_is_the_same_whatever_it_found(files):
    tuned, tested = files

    def words():
        body = section(text_of(tuned, tested), "Packs that only the score")
        return [line for line in body.splitlines() if not line.startswith("|")]

    for value in (0, 7):
        for system in "CE":
            part = tested["results"]["present"][system]["all"]
            for name in part["each_run"]:
                if name.startswith(("only_score", "only_this_rule.SCORE")):
                    put(part, name, [value] * 3)
        if not value:
            before = words()
    assert words() == before
    assert "favours the score" in " ".join(before)
    assert "real buyers need not behave so" in " ".join(before)


def certain(**more):
    """Honest packs only, on which everything that can happen does."""
    return replace(
        simulate.load(),
        **{
            "packs": 300,
            "copied_packs": 0,
            "buyers_who_check": 1,
            "buyers_who_only_scan": 0,
            "buyers_who_check_again": 1,
            "new_device_when_checking_again": 1,
            "family_scans": 1,
            "scanned_before_sale": 1,
        }
        | more,
    )


def test_the_text_on_devices_is_true_of_the_simulation(files):
    """At most four, and only if all of it happens to one pack."""
    body = section(text_of(*files), "What this does not show")
    assert "at most four devices" in body
    systems = {name: set(each.rules) for name, each in replay.load().systems.items()}
    assert [name for name in systems if "R4" in systems[name]] == list("BCDE")
    for rule in ("R1", "R2", "R6"):
        assert [name for name in systems if rule in systems[name]] == ["D", "E"]
    assert "The same people" in body
    assert "favours R4, which counts devices and which B, C, D and E all have" in body
    packs = simulate.run(certain(), 1010)
    assert {len({check.device for check in each.pack.checks}) for each in packs} == {4}
    usual = simulate.load()
    together = usual.buyers_who_check_again * usual.new_device_when_checking_again
    assert together * usual.family_scans * usual.scanned_before_sale < 0.001


def test_what_weighs_against_d_and_e_has_the_shares_of_the_assumptions(files, monkeypatch):
    def body():
        return section(text_of(*files), "What this does not show")

    said = "{} have a family member who scans the label too (R6), and {} check again with a new"
    assert "weigh against D and E, which alone have R1, R2 and R6" in body()
    assert said.format("10 %", "5 %") in body()
    assert "Of the honest packs, 4 % have no recorded sale when the buyer checks (R2)" in body()
    assert "the real ones may be higher or lower" in body()
    others = replace(
        simulate.load(),
        family_scans=0.3,
        buyers_who_check_again=0.5,
        new_device_when_checking_again=0.4,
        sale_not_recorded=0.07,
    )
    monkeypatch.setattr(simulate, "load", lambda: others)
    assert said.format("30 %", "20 %") in body()
    assert "Of the honest packs, 7 % have" in body()


@pytest.mark.parametrize(
    ("habit", "expected"),
    [
        ({}, set()),
        ({"family_scans": 1}, {"R6"}),
        ({"new_device_when_checking_again": 1}, {"R1", "R6"}),
        ({"sale_not_recorded": 1, "sale_recorded_later": 0}, {"R2"}),
    ],
)
def test_the_habits_of_honest_buyers_set_off_the_rules_that_the_text_names(habit, expected):
    none = {
        "family_scans": 0,
        "new_device_when_checking_again": 0,
        "sale_not_recorded": 0,
        "scanned_before_sale": 0,
    }
    packs = simulate.run(certain(**none | habit), 1010)
    found = [{each.rule for each in judge(one.pack, one.pack.checks[-1].at)} for one in packs]
    assert all(each & {"R1", "R2", "R6"} == expected for each in found)


def test_the_text_on_late_checks_is_true_of_the_simulation(files):
    body = section(text_of(*files), "Packs that only the score")
    assert "the buyer of a pack without copies makes the last check at most about 210 days" in body
    assert "Copies are sold over the time after that sale, so they can be checked later" in body
    usual = simulate.load()
    longest = usual.late_first_check_within_days + usual.check_again_within_days
    assert longest == evaluate.SALE_AGE_DAYS == 210
    packs = simulate.run(certain(late_first_checks=1, sale_not_recorded=0), 1010)
    ages = [(each.pack.checks[-1].at - each.pack.sale_at).days for each in packs]
    assert 150 < max(ages) <= 210
    # Copies are sold until 60 days after the sale or the first use, and checked as late.
    copied = certain(late_first_checks=1, sale_not_recorded=0, copied_packs=1)
    packs = simulate.run(copied, 1010)
    assert max((each.pack.checks[-1].at - each.pack.sale_at).days for each in packs) > 210
    # So does the buyer of the genuine pack, if a copy was used first. Hence "without copies".
    first = {simulate.LABEL_ONLY: 0, simulate.CODE_COPIED_AFTER_USE: 0}
    packs = simulate.run(replace(copied, attacks=first | {simulate.COPY_CHECKED_FIRST: 1}), 1010)
    genuine = [
        (check.at - each.pack.sale_at).days
        for each in packs
        for check in each.pack.checks
        if check.device in ("buyer", "buyer, new device")
    ]
    assert max(genuine) > 210


# --- details.md ---


def whole(part, name):
    """The cell, worked out here from the runs alone."""
    values = [each for each in part["each_run"][name] if each is not None]
    if not values:
        return "none"
    share = name in tables.RATES or name.startswith(("recall", "false_alarm"))

    def shown(value):
        return tables.number(value, 3 if share else 1)

    runs = f" ({len(values)} runs)" * (len(values) < len(part["each_run"][name]))
    ends = [str(end) if isinstance(end, int) else shown(end) for end in (min(values), max(values))]
    return f"{shown(fmean(values))} ± {shown(stdev(values))} [{ends[0]} to {ends[1]}]{runs}"


def test_details_have_the_whole_spread_of_every_point(files):
    tuned, tested = files
    put(tested["results"]["present"]["B"]["all"], "tp", [31, 77, 50])
    text = both_pages(files)[1]
    present = {name: each["all"] for name, each in tested["results"]["present"].items()}
    main = (*evaluate.COUNTS, "precision", "recall", "f1", "false_alarm_rate")
    attacks = [f"recall_by_attack.{attack}" for attack in tables.ATTACKS]
    checked = ["recall_if_a_copy_was_checked", "false_alarm_rate_if_checked"]
    delay = ["days", "days_median", "checks_of_copies", "found_at_the_first_check_of_a_copy"]
    for start, names in {
        "Main results": main,
        "Recall by kind of attack, with": attacks,
        "Checked packs only": checked,
        "Warnings that were right by luck": ["tp", "by_luck"],
        "Delay": [*delay, "followed", "fn"],
    }.items():
        found = rows(section(text, start))
        assert [row[0][0] for row in found] == list("ABCDE")
        for row in found:
            part = present[row[0][0]]
            assert row[1 : 1 + len(names)] == [whole(part, name) for name in names]
    found = rows(section(text, "Main results"))
    assert found[1][1] == "52.7 ± 23.1 [31 to 77]"

    severities = {"All": "all", "Medium or High": "medium_or_above", "High": "high"}
    for start, names in {
        "By severity": main,
        "Recall by kind of attack and checked packs, by severity": [*attacks, *checked],
    }.items():
        found = rows(section(text, start))
        assert len(found) == 9
        for row in found:
            part = tested["results"]["present"][row[0][0]][severities[row[1]]]
            assert row[2:] == [whole(part, name) for name in names]

    found = rows(section(text, "By rule"))
    assert len(found) == 18
    for system, rule, *numbers in found:
        rule = {"Score": "SCORE"}.get(rule, rule.split(" ")[0])
        names = [f"{of}.{rule}.{kind}" for of in tables.PARTS for kind in ("copied", "honest")]
        assert numbers == [whole(present[system[0]], name) for name in names]

    for system, order, *numbers in rows(section(text, "Copied packs at the top")):
        name = "first_in_list" + "_without_score" * ("score" not in order)
        for number, place in zip(numbers, (10, 20, 50), strict=True):
            assert number.startswith(whole(present[system[0]], f"{name}.{place}.copied"))

    found = rows(section(text, "Packs that only the score"))
    assert [(row[0][0], row[1]) for row in found] == [
        (system, kind) for system in "CE" for kind in ("Copied", "Honest")
    ]
    for system, kind, *numbers in found:
        kind = kind.lower()
        names = [f"only_this_rule.SCORE.{kind}"]
        names += [f"only_score.{kind}.{age}" for age in evaluate.SALE_AGES]
        assert numbers[:4] == [whole(present[system[0]], name) for name in names]
        luck = whole(present[system[0]], "only_score.copied.by_luck")
        assert numbers[4] == (luck if kind == "copied" else "–")

    for system, kind, *numbers in rows(section(text, "Present and chosen")):
        part = tested["results"][kind.lower()][system[0]]["all"]
        assert numbers == [whole(part, name) for name in main]


def test_details_of_the_variations(files):
    tested = files[1]
    text = both_pages(files)[1]
    keys = {
        "Packs that are copied": "copied_packs",
        "Buyers who check": "buyers_who_check",
        "Attacks without a known code": "LABEL_ONLY",
    }
    titles = ("TP", "FP", "TN", "FN", "Precision", "Recall", "F1", "False alarm rate")
    for title, name in zip(titles, tables.MAIN, strict=True):
        found = rows(section(text, f"{title} under other assumptions"))
        assert len(found) == 9
        for assumption, value, *numbers in found:
            if "present" in value:
                of_case = tested["results"]["present"]
            else:
                [of_case] = [
                    each["results"]
                    for each in tested["variations"]
                    if each["assumption"] == keys[assumption]
                    and f"{each['value'] * 100:g} %" == value
                ]
            assert numbers == [whole(of_case[system]["all"], name) for system in "ABCDE"]


def test_details_say_what_they_are_about_in_each_heading(files):
    text = both_pages(files)[1]
    for title in sections(text):
        assert title.startswith("TRIAL, no result: ") and "simulated" in title
        assert "seeds 1010 to 1012, 3 runs" in title
    assert "not the accuracy of MediShield in the real world" in text
    assert "](details.md)" in text_of(*files) and "](tables.md)" in text


# --- The command ---


@pytest.fixture
def folder(tmp_path, monkeypatch, trial_files):
    """Another root, with the two files. The charts are quick stand-ins."""
    monkeypatch.setattr(evaluate, "ROOT", tmp_path)

    def quick(chart: Chart) -> dict[str, bytes]:
        return {f"{chart.file}{end}": repr(chart).encode() for end in tables.PICTURES}

    monkeypatch.setattr(charts, "files", quick)
    results = tmp_path / evaluate.FOLDER
    results.mkdir(parents=True)
    for name, content in zip((evaluate.TUNING, evaluate.TEST), trial_files, strict=True):
        (tmp_path / name).write_bytes(content)
    return results


def contents(folder):
    return {each.name: each.read_bytes() for each in folder.iterdir()}


def test_the_files_are_written_and_the_check_finds_them_equal(folder, capsys):
    evaluate.main(["tables"])
    made = contents(folder)
    assert set(made) == {"tuning.json", "test.json", "tables.md", "details.md"} | {
        f"{name}{end}"
        for name in (
            "precision-and-recall",
            "false-alarm-rate",
            "recall-by-attack",
            "f1-by-assumption",
        )
        for end in (".svg", ".png")
    }
    assert "The whole spread of every figure" in made["details.md"].decode().splitlines()[0]
    assert "Which copied packs" in made["tables.md"].decode().splitlines()[0]
    evaluate.main(["tables", "--check"])
    assert "same, byte for byte" in capsys.readouterr().out and contents(folder) == made
    for name in re.findall(r"\]\((.*?)\)", made["tables.md"].decode()):
        assert name in made


@pytest.mark.parametrize(
    "name", ["tables.md", "details.md", "recall-by-attack.png", "f1-by-assumption.svg"]
)
@pytest.mark.parametrize("change", ["changed", "missing"])
def test_the_check_names_a_file_that_differs(folder, name, change):
    evaluate.main(["tables"])
    file = folder / name
    file.write_bytes(file.read_bytes() + b"\n") if change == "changed" else file.unlink()
    before = contents(folder)
    with pytest.raises(SystemExit, match=re.escape(name)) as refused:
        evaluate.main(["tables", "--check"])
    assert "Nothing was changed" in str(refused.value) and contents(folder) == before


def test_the_check_finds_a_chart_that_is_no_longer_made(folder):
    evaluate.main(["tables"])
    (folder / "old.png").write_bytes(b"")
    with pytest.raises(SystemExit, match="old.png"):
        evaluate.main(["tables", "--check"])


def test_any_change_in_the_results_needs_new_tables(folder):
    """Also of a figure that no table shows."""
    evaluate.main(["tables"])
    file = folder / "test.json"
    content = json.loads(file.read_text())
    content["results"]["present"]["E"]["all"]["each_run"]["only_score.copied.by_luck"][0] += 1
    file.write_bytes(evaluate.as_bytes(content))
    with pytest.raises(SystemExit, match="tables.md"):
        evaluate.main(["tables", "--check"])


def test_a_choice_that_is_not_that_of_the_results_is_refused(folder):
    file = folder / "tuning.json"
    file.write_bytes(file.read_bytes() + b"\n")
    before = contents(folder)
    with pytest.raises(SystemExit, match="another choice"):
        evaluate.main(["tables"])
    assert contents(folder) == before


@pytest.mark.parametrize(("name", "command"), [("tuning.json", "tune"), ("test.json", "test")])
def test_without_the_two_files_it_says_what_to_run(folder, name, command):
    (folder / name).unlink()
    with pytest.raises(SystemExit, match=f"evaluate {command}"):
        evaluate.main(["tables"])


def test_git_keeps_the_bytes_of_the_results():
    text = (evaluate.ROOT / ".gitattributes").read_text()
    assert "results/detection/* -text" in text.splitlines()


def test_details_of_the_packs_in_a_run(files):
    text = "\n\n".join(tables.details(Results(*as_files(*files))))
    names = [
        "copied",
        *(f"copied_by_attack.{attack}" for attack in tables.ATTACKS),
        "copied_with_a_checked_copy",
        "honest",
        "honest_and_checked",
    ]
    assert [row[1] for row in rows(section(text, "Packs in a run"))] == [
        whole(files[1]["packs"], name) for name in names
    ]


def test_a_share_that_the_file_has_as_a_whole_number_keeps_its_digits():
    figure = tables.Figure("recall of A", 0.0, 0.0, 0, 1, 2, 2, 3)
    assert figure.between() == "0.000 to 1.000"


# --- What was seen: written for these results ---


SEEN = "What was seen, written after the results were known"


def seen(tuned, tested):
    note, *sentences = section(text_of(tuned, tested), SEEN).strip().split("\n")
    return note, [each for each in sentences if each]


def test_what_was_seen_stands_before_the_tables_and_says_when_it_was_written(results):
    titles = [title.split(" (")[0] for title in sections(text_of(*results))]
    assert titles[2:5] == [
        "What this does not show",
        SEEN,
        "Main results, with the present values",
    ]
    note, sentences = seen(*results)
    assert "after the results were known" in note
    assert [each.split(". ")[0] for each in sentences] == [str(n) for n in range(1, 11)]
    assert all(each.endswith(".") for each in sentences)


@pytest.mark.parametrize(
    ("number", "said"),
    [
        (3, "Of the three severity levels, D and E had the highest F1 if only Medium or High"),
        (3, "the score's warnings are Low, so D and E are then the same"),
        (3, "of B, but only narrowly (difference 0.015, 95 % interval 0.001 to 0.029)."),
        (5, "The score knows the age of a recorded sale, and in the simulation checks more than"),
        (5, "nearly always those of copies, which could favour it. But in no run did the score"),
        (5, "at such an age, so this added no pack to those that the rules found. In E, "),
        (7, "before anybody had checked a copy, or although nobody ever did"),
        (8, "one assumption was changed at a time, see “Other assumptions, with the present"),
        (9, "In none of the six changed cases is it shown that the score raised F1"),
        (10, "nobody had checked a copy of 7.2 of them, and no rule warned about the other 30.9."),
    ],
)
def test_the_words_of_what_was_seen_are_exact(results, number, said):
    assert said in seen(*results)[1][number - 1]
    assert any(title.startswith(tables.OTHER) for title in sections(text_of(*results)))


def test_a_trial_has_no_such_sentences(files):
    assert SEEN not in text_of(*files)


def test_every_figure_of_what_was_seen_is_that_of_the_runs(results):
    """Worked out here from the single runs, in the order in which they stand in the text."""
    tested = results[1]
    present = tested["results"]["present"]

    def mean(system, name, severity="all"):
        part = present[system][severity]["each_run"][name]
        return tables.number(fmean(part), 3 if name == "f1" else 1)

    def case(assumption, value, system):
        [found] = [
            each["results"][system]["all"]["each_run"]["f1"]
            for each in tested["variations"]
            if (each["assumption"], each["value"]) == (assumption, value)
        ]
        return tables.number(fmean(found), 3)

    def difference(first, second, name):
        pair = zip(
            *(present[each]["all"]["each_run"][name] for each in (first, second)), strict=True
        )
        return tables.number(abs(fmean(one - other for one, other in pair)), 1)

    def not_found(system):
        """All, those of which nobody checked a copy, and the others."""
        packs = tested["packs"]["each_run"]
        each_run = present[system]["all"]["each_run"]
        checked = packs["copied_with_a_checked_copy"]
        shares = each_run["recall_if_a_copy_was_checked"]
        missed = [round(n * (1 - share)) for n, share in zip(checked, shares, strict=True)]
        others = [all_ - one for all_, one in zip(each_run["fn"], missed, strict=True)]
        return [tables.number(fmean(each), 1) for each in (each_run["fn"], others, missed)]

    def pair(first, second):
        return [mean(each, name) for name in ("tp", "fp", "f1") for each in (first, second)]

    of_b, of_d = (
        present[system][severity]["each_run"]["f1"]
        for system, severity in (("B", "all"), ("D", "medium_or_above"))
    )
    by = [one - other for one, other in zip(of_b, of_d, strict=True)]
    reach = 2.0452296421327 * stdev(by) / 30**0.5  # Student's t for 30 runs
    narrowly = [f"{each:.3f}" for each in (fmean(by), fmean(by) - reach, fmean(by) + reach)]
    copied = tables.number(fmean(tested["packs"]["each_run"]["copied"]), 1)
    main = pair("D", "B")
    middle = "medium_or_above"
    ages = [f"only_score.{kind}.up_to_210_days" for kind in ("copied", "honest")]
    unsold = [f"only_score.{kind}.no_recorded_sale" for kind in ("copied", "honest")]
    luck = [mean("D", "by_luck"), mean("D", "tp"), mean("E", "by_luck"), mean("E", "tp")]
    expected = [
        [*main[:2], copied, *main[2:]],
        pair("E", "C"),
        [
            *(mean("D", name, middle) for name in ("tp", "fp", "f1")),
            *(mean("D", "f1"), mean("E", "f1"), mean("D", "f1", "high"), mean("B", "f1")),
            *(narrowly[0], "95", *narrowly[1:]),
        ],
        [
            *(mean(each, "f1") for each in "DEBC"),
            *(difference(*each, name) for name in ("tp", "fp") for each in ("ED", "CB")),
        ],
        [
            "210",
            *(mean("E", name) for name in (*ages, *unsold)),
            *(mean("C", name) for name in unsold),
        ],
        [
            "10",
            mean("E", "first_in_list.10.copied"),
            mean("E", "first_in_list_without_score.10.copied"),
        ],
        [*luck, mean("B", "by_luck"), mean("C", "by_luck")],
        [
            *("10", case("buyers_who_check", 0.1, "D"), case("buyers_who_check", 0.1, "B")),
            *("10", case("copied_packs", 0.1, "D"), case("copied_packs", 0.1, "B")),
        ],
        ["10"],
        [*not_found("E"), not_found("B")[0], *not_found("B")[1:]],
    ]
    for sentence, numbers in zip(seen(*results)[1], expected, strict=True):
        text = sentence.split(". ", 1)[1].replace("F1", "")
        assert re.findall(r"\d+(?:\.\d+)?", text) == numbers, sentence


def times(part, name, factor):
    put(part, name, [each * factor for each in part["each_run"][name]])


def like(part, name, other, other_name=None):
    put(part, name, list(other["each_run"][other_name or name]))


def in_case(tested, assumption, value, change):
    [case] = [
        each
        for each in tested["variations"]
        if (each["assumption"], each["value"]) == (assumption, value)
    ]
    change({name: each["all"] for name, each in case["results"].items()}, case["differences"])


def lowers_no_more(_, differences):
    differences[0]["figures"]["f1"] |= {"low": -0.01, "high": 0.01}


CHANGES = {
    "D found no more than B": (1, lambda t, p: like(p["D"], "tp", p["B"])),
    "D warned about few honest packs": (1, lambda t, p: like(p["D"], "fp", p["B"])),
    "D not ten times as many": (1, lambda t, p: put(p["D"], "fp", [5, 6] * 15)),
    "D as good as B": (1, lambda t, p: like(p["D"], "f1", p["B"])),
    "E found no more than C": (2, lambda t, p: like(p["E"], "tp", p["C"])),
    "E not ten times as many": (2, lambda t, p: put(p["C"], "fp", [30, 31] * 15)),
    "E as good as C": (2, lambda t, p: like(p["C"], "f1", p["E"])),
    "E is not D without the score": (
        3,
        lambda t, p: times(t["results"]["present"]["E"]["medium_or_above"], "tp", 2),
    ),
    "High alone is as good": (
        3,
        lambda t, p: [
            like(each["high"], "f1", each["medium_or_above"])
            for each in (t["results"]["present"]["D"], t["results"]["present"]["E"])
        ],
    ),
    "Medium or High is no better than all": (
        3,
        lambda t, p: [
            like(each["medium_or_above"], "f1", p["D"])
            for each in (t["results"]["present"]["D"], t["results"]["present"]["E"])
        ],
    ),
    "Medium or High is better than B": (
        3,
        lambda t, p: [
            times(each["medium_or_above"], "f1", 1.1)
            for each in (t["results"]["present"]["D"], t["results"]["present"]["E"])
        ],
    ),
    "Medium or High is far below B": (
        3,
        lambda t, p: [
            times(t["results"]["present"][each]["medium_or_above"], "f1", 0.95) for each in "DE"
        ],
    ),
    "the score does not lower F1": (4, lambda t, p: f1_interval(t, -0.01, 0.01)),
    "the score adds to F1 of B": (4, lambda t, p: f1_interval(t, 0.01, 0.02, pair=1)),
    "the score found no more copies": (
        4,
        lambda t, p: t["differences"]["present"][0]["figures"]["tp"].update(low=-0.1),
    ),
    "the score brought no false alarms": (
        4,
        lambda t, p: t["differences"]["present"][1]["figures"]["fp"].update(low=-0.1),
    ),
    "a late copy": (
        5,
        lambda t, p: put(p["E"], "only_score.copied.above_210_days", [0] * 29 + [1]),
    ),
    "a late honest pack": (
        5,
        lambda t, p: put(p["C"], "only_score.honest.above_210_days", [0] * 29 + [1]),
    ),
    "C saw a sale": (
        5,
        lambda t, p: put(p["C"], "only_score.copied.up_to_210_days", [0] * 29 + [1]),
    ),
    "no worse list": (
        6,
        lambda t, p: like(
            p["E"], "first_in_list.10.copied", p["E"], "first_in_list_without_score.10.copied"
        ),
    ),
    "a short list": (6, lambda t, p: put(p["E"], "first_in_list.10.packs", [10] * 29 + [9])),
    "D had no more luck": (7, lambda t, p: like(p["D"], "by_luck", p["B"])),
    "E had no more luck": (7, lambda t, p: like(p["E"], "by_luck", p["C"])),
    "D not better with few buyers": (
        8,
        lambda t, p: in_case(t, "buyers_who_check", 0.1, lambda s, _: like(s["D"], "f1", s["B"])),
    ),
    "E better with many copies": (
        8,
        lambda t, p: in_case(t, "copied_packs", 0.1, lambda s, _: times(s["E"], "f1", 1.2)),
    ),
    "B not better in another case": (
        8,
        lambda t, p: in_case(t, "LABEL_ONLY", 0.8, lambda s, _: like(s["D"], "f1", s["B"])),
    ),
    "the score lowers F1 in fewer cases": (
        9,
        lambda t, p: in_case(t, "LABEL_ONLY", 0.8, lowers_no_more),
    ),
    "the score lowers neither F1 in a case": (
        9,
        lambda t, p: in_case(
            t, "LABEL_ONLY", 0.8, lambda _, pairs: [lowers_no_more(_, [pair]) for pair in pairs]
        ),
    ),
    "a case less": (8, lambda t, p: t["variations"].pop()),
    "all missed packs were checked": (
        10,
        lambda t, p: like(p["E"], "recall_if_a_copy_was_checked", p["B"]),
    ),
    "none of the missed packs was checked": (
        10,
        lambda t, p: put(p["B"], "recall_if_a_copy_was_checked", [1.0] * 30),
    ),
}


@pytest.mark.parametrize("change", CHANGES)
def test_it_stops_if_a_sentence_no_longer_fits(results, change):
    tuned, tested = results
    number, change = CHANGES[change]
    change(tested, {name: each["all"] for name, each in tested["results"]["present"].items()})
    with pytest.raises(SystemExit, match=f"sentence {number} of “What was seen”") as refused:
        text_of(tuned, tested)
    assert "Nothing was changed" in str(refused.value)


def test_files_that_no_longer_fit_a_sentence_are_not_written(folder, results):
    tuned, tested = results
    f1_interval(tested, 0.01, 0.02)
    for name, content in zip(("tuning.json", "test.json"), as_files(tuned, tested), strict=True):
        (folder / name).write_bytes(content)
    before = contents(folder)
    with pytest.raises(SystemExit, match="sentence 4"):
        evaluate.main(["tables"])
    assert contents(folder) == before


def test_the_stored_tables_belong_to_the_stored_results(stored):
    """The charts are compared by "evaluate tables --check" only: they take long."""
    results = Results(*stored)
    for name, content in ((tables.TABLES, tables.page), (tables.DETAILS, tables.details)):
        text = "\n\n".join(content(results)) + "\n"
        assert (evaluate.ROOT / evaluate.FOLDER / name).read_text() == text
