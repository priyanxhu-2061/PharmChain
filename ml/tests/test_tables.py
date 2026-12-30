"""tables.md: every number is that of the two files, and every sentence is right for whatever the
numbers are. The numbers here come from training seeds or are made up, and are no result."""

import json
import re
from dataclasses import asdict

import pytest

import charts
import evaluate
import measures
import tables
from charts import Chart
from tables import Results


@pytest.fixture
def files(trial_files):
    """The contents of both files, to be changed by a test."""
    return [json.loads(each) for each in trial_files]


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


def rows(body, number=0):
    """The cells of a table, without its head."""
    found = re.findall(r"(?:^\|.*\n?)+", body, flags=re.M)[number]
    return [
        [cell.strip() for cell in line.strip("|").split("|")] for line in found.splitlines()[2:]
    ]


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


def test_the_headings_of_the_test_seeds_name_them_and_are_no_trial(files):
    tuned, tested = files
    tested["seeds"] = list(range(3000, 3030))  # only the names of the seeds: nothing is simulated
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


# A number that stands nowhere else, in the figure, its place in the file and its section.
MARKS = [
    ("Main results, with", "D", "all", "recall", 0.4321, "0.432"),
    ("Main results: smallest", "D", "all", "tp", 4321, "4321 to 4321"),
    ("Recall by kind", "E", "all", "recall_by_attack.CODE_COPIED_AFTER_USE", 0.4321, "0.432"),
    ("Checked packs only", "C", "all", "recall_if_a_copy_was_checked", 0.4321, "0.432"),
    ("Checked packs only", "C", "all", "false_alarm_rate_if_checked", 0.4321, "0.432"),
    ("By severity", "D", "high", "precision", 0.4321, "0.432"),
    ("By severity", "E", "medium_or_above", "fp", 432.1, "432.1"),
    ("By rule", "D", "all", "packs_by_rule.R6.honest", 432.1, "432.1"),
    ("By rule", "E", "all", "only_this_rule.SCORE.copied", 432.1, "432.1"),
    ("Warnings that were right by luck", "D", "all", "by_luck", 432.1, "432.1"),
    ("Delay", "D", "all", "days", 432.1, "432.1"),
    ("Delay", "D", "all", "days_median", 432.1, "432.1"),
    ("Delay", "D", "all", "checks_of_copies", 432.1, "432.1"),
    ("Delay", "D", "all", "fn", 432.1, "432.1"),
    ("Copied packs at the top", "E", "all", "first_in_list.20.copied", 432.1, "432.1"),
    (
        "Copied packs at the top",
        "E",
        "all",
        "first_in_list_without_score.50.copied",
        432.1,
        "432.1",
    ),
]


@pytest.mark.parametrize(("start", "system", "severity", "name", "value", "shown"), MARKS)
def test_each_figure_stands_in_its_table_and_its_row(
    files, start, system, severity, name, value, shown
):
    tuned, tested = files
    assert shown not in section(text_of(*files), start)
    put(tested["results"]["present"][system][severity], name, [value] * 3)
    body = section(text_of(tuned, tested), start)
    lines = [line for line in body.splitlines() if shown in line]
    assert len(lines) == 1 and lines[0].startswith(f"| {system}")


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
    row = rows(section(text_of(tuned, tested), "Copied packs at the top"))[0]
    assert row[2:4] == ["7.0 ± 0.0 of 9.0", "15.0 ± 0.0"]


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
        (1899.33, 1, "1899.3"),
    ],
)
def test_a_number_that_is_not_0_never_reads_as_0(value, digits, text):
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
        "C knows the time of the sale through its score",
        "always recorded at once",
        "New evidence for a warning that was already open counts as well",
        "no other rule of the same system",
    ],
)
def test_what_a_reader_must_know_stands_there(files, said):
    assert said in text_of(*files)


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
    assert set(made) == {"tuning.json", "test.json", "tables.md"} | {
        f"{name}{end}"
        for name in (
            "precision-and-recall",
            "false-alarm-rate",
            "recall-by-attack",
            "f1-by-assumption",
        )
        for end in (".svg", ".png")
    }
    evaluate.main(["tables", "--check"])
    assert "same, byte for byte" in capsys.readouterr().out and contents(folder) == made
    for name in re.findall(r"\]\((.*?)\)", made["tables.md"].decode()):
        assert name in made


@pytest.mark.parametrize("name", ["tables.md", "recall-by-attack.png", "f1-by-assumption.svg"])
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
