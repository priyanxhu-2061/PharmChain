"""Makes the tables and charts of the evaluation from results/detection/tuning.json and test.json:
"bash app.sh evaluate tables [--check]". Nothing is simulated here, and nothing is worked out but
means and the like, which a reader could work out again from these two files.

No sentence may assume how the results are. Where a text depends on them, the code chooses it.
"""

import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from math import floor, log10

import charts
import evaluate
import measures
from charts import Bar, Chart, Panel
from replay import SCORE, SEVERITY

TABLES = "tables.md"
PICTURES = (".svg", ".png")

SYSTEMS = ("A", "B", "C", "D", "E")
MAIN = (*evaluate.COUNTS, "precision", "recall", "f1", "false_alarm_rate")
RATES = MAIN[4:]
# As names of figures in a sentence and at the head of a column.
NAMES = {
    "tp": "TP",
    "fp": "FP",
    "tn": "TN",
    "fn": "FN",
    "precision": "Precision",
    "recall": "Recall",
    "f1": "F1",
    "false_alarm_rate": "False alarm rate",
}
ATTACKS = {
    "LABEL_ONLY": "Label copied, code not known",
    "CODE_COPIED_AFTER_USE": "Label and code copied after use",
    "COPY_CHECKED_FIRST": "Label and code copied, a copy checked first",
}
ASSUMPTIONS = {
    "copied_packs": "Packs that are copied",
    "buyers_who_check": "Buyers who check",
    "LABEL_ONLY": "Attacks without a known code",
}
RULES = {
    "R1": "The right code is entered again, on another device than the one that used it",
    "R2": "The right code is entered, but no sale is recorded",
    "R3": "{wrong_codes} or more wrong codes in 24 hours",
    "R4": "{devices} or more devices",
    "R5": "{scans} or more scans in 10 minutes",
    "R6": "Another device scans the label after the code was used",
    SCORE: "The anomaly score is above its limit",
}
VALUES = {
    "wrong_codes": "R3: wrong codes",
    "devices": "R4: devices",
    "scans": "R5: scans",
    "score_percentile": "Score: percentile",
}
SEVERITIES = {"all": "All", "medium_or_above": "Medium or High", "high": "High"}


def write(check: bool) -> None:
    """Called by evaluate.py."""
    for name, command in ((evaluate.TUNING, "tune"), (evaluate.TEST, "test")):
        evaluate.must_exist(name, command)
    made = make(*((evaluate.ROOT / name).read_bytes() for name in (evaluate.TUNING, evaluate.TEST)))
    if check:
        compare(made)
    else:
        for name, content in made.items():
            evaluate.finish(evaluate.FOLDER + name, content, check=False)


def compare(made: dict[str, bytes]) -> None:
    """Names every file that differs, and changes nothing."""
    folder = evaluate.ROOT / evaluate.FOLDER
    stored = {each.name for each in folder.iterdir() if each.suffix in PICTURES} | made.keys()
    wrong = []
    for name in sorted(stored):
        file = folder / name
        if name not in made:
            wrong.append(f"{name} (no chart of this program)")
        elif not file.is_file():
            wrong.append(f"{name} (missing)")
        elif file.read_bytes() != made[name]:
            wrong.append(
                name + (first_difference(file.read_bytes(), made[name]) * (name == TABLES))
            )
    if wrong:
        raise SystemExit(
            f"In {evaluate.FOLDER}, these files are not what the program gives now: "
            f"{', '.join(wrong)}. Nothing was changed. Run: bash app.sh evaluate tables. "
            f"If only charts differ and this is another computer, see the end of {TABLES}."
        )
    print(f"{len(made)} files in {evaluate.FOLDER} are the same, byte for byte.")


def first_difference(stored: bytes, made: bytes) -> str:
    pairs = zip(stored.split(b"\n"), made.split(b"\n"), strict=False)
    number = next((n for n, (one, other) in enumerate(pairs, 1) if one != other), None)
    return f" (from line {number} on)" if number else " (its length)"


def make(tuned: bytes, tested: bytes) -> dict[str, bytes]:
    """Every file by its name."""
    results = Results(tuned, tested)
    made = {TABLES: "\n\n".join(page(results)).encode() + b"\n"}
    for chart in all_charts(results):
        made |= charts.files(chart)
    return made


# --- What the two files hold ---


@dataclass(frozen=True)
class Figure:
    """One figure over all runs. Tables and charts both take their numbers from here."""

    # With its system, for the note on runs without a value.
    name: str
    mean: float | None
    deviation: float | None
    smallest: float | None
    largest: float | None
    # Those that have a value, and all.
    runs: int
    of: int
    digits: int

    def text(self) -> str:
        return number(self.mean, self.digits)

    def with_deviation(self) -> str:
        if self.deviation is None:
            return self.text() + self.fewer()
        return f"{self.text()} ± {number(self.deviation, self.digits)}{self.fewer()}"

    def between(self) -> str:
        if self.mean is None:
            return self.text()
        ends = [
            str(each) if isinstance(each, int) else number(each, self.digits)
            for each in (self.smallest, self.largest)
        ]
        return f"{' to '.join(ends)}{self.fewer()}"

    def fewer(self) -> str:
        """How many runs have a value, if some have none."""
        if self.runs in (0, self.of):
            return ""
        return f" ({self.runs} run{'s' * (self.runs > 1)})"


class Results:
    def __init__(self, tuned: bytes, tested: bytes) -> None:
        try:
            self.tuning, self.test = json.loads(tuned), json.loads(tested)
        except ValueError as error:
            raise SystemExit(f"{evaluate.TUNING} or {evaluate.TEST} is no JSON: {error}") from None
        if self.test["tuning_sha256"] != evaluate.sha256(tuned):
            raise SystemExit(
                f"{evaluate.TEST} was made with another choice of values than the one in "
                f"{evaluate.TUNING}. Bring the two files of one commit back. Nothing was changed."
            )
        self.hashes = {
            evaluate.TUNING: evaluate.sha256(tuned),
            evaluate.TEST: evaluate.sha256(tested),
        }
        self.seeds = self.test["seeds"]
        self.runs = len(self.seeds)

    def title(self, system: str) -> str:
        return f"{system}: {self.test['systems'][system]['title']}"

    def rules(self, system: str) -> list[str]:
        return self.test["systems"][system]["rules"]

    def figure(
        self, system: str, name: str, kind: str = "present", severity: str = "all"
    ) -> Figure:
        part = self.test["results"][kind][system][severity]
        return figure(part, name, f"{label(name)} of {system}")

    def each_run(self, system: str, name: str) -> list[float]:
        return self.test["results"]["present"][system]["all"]["each_run"][name]

    def packs(self, name: str) -> Figure:
        return figure(self.test["packs"], name, label(name))

    def cases(self, assumption: str) -> list[dict]:
        """The present case and its variations, in the order of the number that is varied. The
        present one is the main result itself: the same runs."""
        varied = [each for each in self.test["variations"] if each["assumption"] == assumption]
        present = {
            "value": varied[0]["present"],
            "results": self.test["results"]["present"],
            "differences": self.test["differences"]["present"],
            "is_present": True,
        }
        return sorted([present, *varied], key=lambda case: case["value"])

    def varied(self, assumption: str, case: dict, system: str, name: str) -> Figure:
        where = (
            f"{label(name)} of {system} for “{ASSUMPTIONS[assumption]}” {percent(case['value'])}"
        )
        return figure(case["results"][system]["all"], name, where)

    def chosen_values(self, system: str) -> dict[str, float]:
        return plain(self.test["values"]["chosen"][system])


def figure(part: dict, name: str, label: str) -> Figure:
    runs = len(part["each_run"][name])
    return Figure(label, **part["spread"][name], of=runs, digits=digits_of(name))


def digits_of(name: str) -> int:
    """Shares from 0 to 1 have three, all others one."""
    share = name in RATES or name.startswith("recall") or name.startswith("false_alarm_rate")
    return 3 if share else 1


def label(name: str) -> str:
    """For the note on runs without a value."""
    first, _, part = name.partition(".")
    known = {
        "recall_by_attack": "recall",
        "recall_if_a_copy_was_checked": "recall over the packs with a checked copy",
        "false_alarm_rate_if_checked": "false alarm rate over the checked packs",
        "days": "mean delay in days",
        "days_median": "median delay in days",
        "checks_of_copies": "delay in checks",
    }
    text = known.get(first) or NAMES.get(first, first.replace("_", " "))
    if text not in ("F1", "TP", "FP", "TN", "FN"):
        text = text[0].lower() + text[1:]
    return f"{text} for “{ATTACKS[part]}”" if part in ATTACKS else text


def plain(values: dict) -> dict[str, float]:
    """The limit of the score by its percentile only."""
    return {
        ("score_percentile" if name == "score_limit" else name): (
            value["percentile"] if name == "score_limit" else value
        )
        for name, value in values.items()
    }


# --- Numbers as text ---


def number(value: float | None, digits: int) -> str:
    """A number that is not 0 never reads as 0: it gets more digits if it needs them."""
    if value is None:
        return "none"
    while value and round(value, digits) == 0:
        digits += 1
    return f"{value:.{digits}f}"


def signed(value: float, digits: int) -> str:
    sign = "+" if value > 0 else "−" if value < 0 else ""
    return sign + number(abs(value), digits)


def percent(share: float) -> str:
    return f"{share * 100:g} %"


def listed(parts: Sequence[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


# --- Parts of the page ---


def heading(results: Results, text: str, level: int = 2, tuning: bool = False) -> str:
    """Somebody may read one table alone. So each heading says what the numbers are about."""
    seeds = results.tuning["seeds"] if tuning else results.seeds
    return f"{'#' * level} {trial(results)}{text} ({about(seeds, 'tuning ' * tuning)})"


def about(seeds: Sequence[int], purpose: str = "") -> str:
    return f"simulated packs, {purpose}{seeds_and_runs(seeds)}"


def seeds_and_runs(seeds: Sequence[int]) -> str:
    return f"seeds {evaluate.span(seeds)}, {len(seeds)} run{'s' * (len(seeds) > 1)}"


def trial(results: Results) -> str:
    """If either file is one, everything is."""
    files = (results.tuning, results.test)
    return "TRIAL, no result: " * any(evaluate.is_trial(each["seeds"]) for each in files)


Cell = str | Figure


def table(
    head: Sequence[str],
    rows: Iterable[Sequence[Cell]],
    show: Callable[[Figure], str] = Figure.with_deviation,
) -> str:
    """With a note below it if a figure has no value in some of the runs."""
    rows = [list(row) for row in rows]
    lines = [head, ["---"] * len(head)]
    lines += [[show(cell) if isinstance(cell, Figure) else cell for cell in row] for row in rows]
    text = "\n".join(f"| {' | '.join(line)} |" for line in lines)
    note = fewer_runs([cell for row in rows for cell in row if isinstance(cell, Figure)], False)
    return f"{text}\n\n{note}" if note else text


def fewer_runs(figures: Iterable[Figure], name_them: bool) -> str:
    """Empty if every figure has a value in every run. A chart has no room for the number of runs
    beside a figure, so there the figures are named."""
    fewer = {
        each.name: f"{each.name}: {each.runs} of {each.of}"
        for each in figures
        if each.runs < each.of
    }
    if not fewer:
        return ""
    if name_them:
        named = "; ".join(fewer.values())
        return f"Runs with nothing to measure are left out. Runs with a value: {named}."
    return (
        "“None” means that there was nothing to divide by or to measure in any run, such as the "
        "precision without any warning. If this was so in some of the runs, these are left out, "
        "and the number of the others stands in brackets."
    )


def image(chart: Chart) -> str:
    return f"![{chart.title}. {chart.subtitle}]({chart.file}.svg)"


# --- The page ---


def page(results: Results) -> list[str]:
    parts = [
        introduction,
        main_results,
        by_attack,
        checked_only,
        by_severity,
        by_rule,
        luck,
        delays,
        first_in_list,
        what_the_score_adds,
        chosen_values,
        variations,
        how_it_was_made,
    ]
    return [paragraph for part in parts for paragraph in part(results)]


def introduction(results: Results) -> list[str]:
    packs = results.packs
    c_sees_sale = (
        "C knows the time of the sale through its score. In the simulation, the sale of a pack "
        "whose code was copied is always recorded at once, which real sales need not be."
    )
    rows = [
        [
            results.title(name),
            ", ".join(results.rules(name)).replace(SCORE, "score") or "none",
            "yes" if results.test["systems"][name]["sees_codes"] else "no",
        ]
        for name in SYSTEMS
    ]
    return [
        heading(results, "Which copied packs does each part of the detection find?", 1),
        heading(results, "What was measured"),
        "A computer program simulated the sale of medicine packs and the checks by their buyers. "
        "Some packs were copied. Five systems judged the same packs after every check. E is the "
        "application as it is. A only looks up whether a code is registered, so by construction it "
        "never warns about a copy of a registered code.",
        table(["System", "Rules", "Sees scratch codes and use"], rows),
        c_sees_sale,
        f"Each run has {results.test['packs_per_run']} packs. On average, "
        f"{packs('copied').text()} of them were copied, and somebody checked a copy of "
        f"{packs('copied_with_a_checked_copy').text()} of these. Of the {packs('honest').text()} "
        f"packs without copies, called honest here, {packs('honest_and_checked').text()} were "
        "checked. Once a system has warned about a pack, the warning stays.",
        "Tables give the mean of the runs ± the standard deviation, unless they say otherwise. "
        "Precision, recall, F1 and false alarm rate are shares from 0 to 1.",
        heading(results, "What this does not show"),
        "The project itself made up how buyers and copies behave (`ml/assumptions.toml`). No real "
        "buyer, medicine or copy was observed. The figures compare the systems under these "
        "assumptions. They are not the accuracy of MediShield in the real world. The spread is "
        "that of chance between runs and does not show whether the assumptions are right.",
    ]


def main_results(results: Results) -> list[str]:
    head = ["System", *(NAMES[name] for name in MAIN)]
    rows = [
        [results.title(name), *(results.figure(name, each) for each in MAIN)] for name in SYSTEMS
    ]
    return [
        heading(results, "Main results, with the present values"),
        "The present values are the limits that the application uses. They were fixed before any "
        "result was known. TP: copied packs with a warning. FP: honest packs with a warning, which "
        "are false alarms. TN and FN: honest and copied packs without one, also if nobody checked "
        "them. Precision is the share of the warnings that were right, and recall the share of the "
        "copied packs that were found. F1 joins the two: 2 TP / (2 TP + FP + FN). The false alarm "
        "rate is the share of the honest packs with a warning.",
        table(head, rows),
        heading(results, "Main results: smallest and largest run", 3),
        table(head, rows, Figure.between),
        image(precision_and_recall(results)),
        image(false_alarms(results)),
    ]


def by_attack(results: Results) -> list[str]:
    names = {attack: f"recall_by_attack.{attack}" for attack in ATTACKS}
    counts = [
        f"{results.packs(f'copied_by_attack.{attack}').text()} packs for “{title}”"
        for attack, title in ATTACKS.items()
    ]
    return [
        heading(results, "Recall by kind of attack, with the present values"),
        f"On average, a run had {listed(counts)}.",
        table(
            ["System", *ATTACKS.values()],
            [
                [results.title(name), *(results.figure(name, each) for each in names.values())]
                for name in SYSTEMS
            ],
        ),
        image(recall_by_attack(results)),
    ]


CHECKED = ("recall_if_a_copy_was_checked", "false_alarm_rate_if_checked")


def checked_only(results: Results) -> list[str]:
    return [
        heading(results, "Checked packs only, with the present values"),
        "No system can judge a pack that nobody checks. Here, recall is taken only over the copied "
        "packs of which somebody checked a copy, and the false alarm rate only over the honest "
        "packs that somebody checked.",
        table(
            ["System", "Recall", "False alarm rate"],
            [
                [results.title(name), *(results.figure(name, each) for each in CHECKED)]
                for name in SYSTEMS
            ],
        ),
    ]


def by_severity(results: Results) -> list[str]:
    figures = ("tp", "fp", *RATES)
    by_level = {
        level: [rule for rule, each in SEVERITY.items() if each == level and rule != "R7"]
        for level in measures.SEVERITIES
    }
    levels = "; ".join(
        f"{level.capitalize()}: {listed(rules).replace(SCORE, 'the score')}"
        for level, rules in by_level.items()
    )
    return [
        heading(results, "By severity of the warning, with the present values"),
        f"{levels}. “Medium or High” and “High” count only the rules of that severity, as if the "
        "system had no others. So the score counts under “All” only.",
        table(
            ["System", "Warnings that count", *(NAMES[name] for name in figures)],
            [
                [
                    results.title(name),
                    title,
                    *(results.figure(name, each, severity=severity) for each in figures),
                ]
                for name in evaluate.SYSTEMS_BY_SEVERITY
                for severity, title in SEVERITIES.items()
            ],
        ),
    ]


def by_rule(results: Results) -> list[str]:
    values = plain(results.test["values"]["present"]["E"])
    meanings = [[each.replace(SCORE, "Score"), RULES[each].format(**values)] for each in RULES]
    figures = [f"{part}.{{}}.{kind}" for part in PARTS for kind in evaluate.KINDS]
    return [
        heading(results, "By rule, with the present values"),
        table(["Rule", "Warns if"], meanings),
        "Several rules can warn about one pack. The last two columns count the packs about which "
        "no other rule of the same system warned.",
        table(
            [
                "System",
                "Rule",
                "Copied packs",
                "Honest packs",
                "Only this rule: copied packs",
                "Only this rule: honest packs",
            ],
            [
                [
                    name,
                    rule.replace(SCORE, "Score"),
                    *(results.figure(name, each.format(rule)) for each in figures),
                ]
                for name in SYSTEMS
                for rule in results.rules(name)
            ],
        ),
    ]


PARTS = ("packs_by_rule", "only_this_rule")


def luck(results: Results) -> list[str]:
    return [
        heading(results, "Warnings that were right by luck, with the present values"),
        "A copied pack can get a warning before anybody has checked a copy, or although nobody "
        "ever does. Then only checks of the genuine pack led to it, and it was right by luck. Such "
        "packs are part of TP.",
        table(
            ["System", "Copied packs with a warning (TP)", "Of these, by luck"],
            [
                [results.title(name), results.figure(name, "tp"), results.figure(name, "by_luck")]
                for name in SYSTEMS
            ],
        ),
    ]


def delays(results: Results) -> list[str]:
    def warned_but_not_followed(system: str) -> Figure:
        both = zip(
            results.each_run(system, "tp"), results.each_run(system, "followed"), strict=True
        )
        spread = measures.spread([found - followed for found, followed in both])
        name = f"packs left out of {system}"
        return Figure(name, *(getattr(spread, each) for each in SPREAD), of=results.runs, digits=1)

    figures = ("days", "days_median", "checks_of_copies", "found_at_the_first_check_of_a_copy")
    return [
        heading(results, "Delay of the warning, with the present values"),
        "The delay runs from the first check of a copy to the first warning from then on. New "
        "evidence for a warning that was already open counts as well. The check that led to the "
        "warning is counted, so 1 is the least. Packs without such a warning have no delay and are "
        "left out: the last two columns say how many, so a short delay alone does not make a "
        "system good.",
        table(
            [
                "System",
                "Days, mean",
                "Days, median",
                "Checks of copies, mean",
                "Found at the first check of a copy",
                "Packs with a delay",
                "Left out: never found (FN)",
                "Left out: warning only before a copy was checked",
            ],
            [
                [
                    results.title(name),
                    *(results.figure(name, each) for each in (*figures, "followed", "fn")),
                    warned_but_not_followed(name),
                ]
                for name in SYSTEMS
            ],
        ),
    ]


SPREAD = ("mean", "deviation", "smallest", "largest", "runs")


def first_in_list(results: Results) -> list[str]:
    def row(system: str, order: str, title: str) -> list[str]:
        cells = []
        for place in measures.FIRST_PACKS:
            copied = results.figure(system, f"{order}.{place}.copied")
            packs = results.figure(system, f"{order}.{place}.packs")
            shorter = f" of {packs.text()}" if packs.mean < place else ""
            cells.append(copied.with_deviation() + shorter)
        return [results.title(system), title, *cells]

    rows = []
    for name in evaluate.TUNED:
        if SCORE in results.rules(name):
            rows.append(row(name, "first_in_list", "Severity, score, last time"))
        rows.append(row(name, "first_in_list_without_score", "Severity, last time"))
    return [
        heading(
            results, "Copied packs at the top of the regulator's list, with the present values"
        ),
        "The regulator works from the top of a list. How many of the first 10, 20 and 50 packs are "
        "copied? The application orders by severity, then score, then the time of the last new "
        "evidence. For C and E, the second row has the same packs, ordered without the score. The "
        "list is taken once, at the end of each run. If it was shorter on average, the cell says "
        "so.",
        table(
            ["System", "Order", *(f"First {place}" for place in measures.FIRST_PACKS)],
            rows,
        ),
    ]


# --- What the score adds ---


def what_the_score_adds(results: Results) -> list[str]:
    differences = results.test["differences"]
    return [
        heading(results, "Does the score add anything? With the present values"),
        "The rule was fixed before any result: the score adds to F1 only if the whole 95 % "
        "interval of the mean difference between two systems on the same runs (Student's t) is "
        "above 0.",
        difference_table(results, "present"),
        *(answer(each) for each in differences["present"]),
        heading(results, "The same differences with the chosen values", 3),
        "Each system has its own chosen values here (see the next section). The answer above rests "
        "on the present values, not on these.",
        difference_table(results, "chosen"),
        *(comparison(results, each) for each in differences["chosen"]),
    ]


def difference_table(results: Results, kind: str) -> str:
    rows = []
    for each in results.test["differences"][kind]:
        figures = each["figures"]
        rows.append(
            [
                f"{each['first']} minus {each['second']}",
                *(with_interval(figures[name], digits_of(name)) for name in ("f1", "tp", "fp")),
            ]
        )
    head = ["Mean difference (95 % interval)", "F1", "Extra copies found", "Extra false alarms"]
    text = table(head, rows)
    fewer = [
        f"{each['first']} minus {each['second']}: {each['figures']['f1']['runs']} of {results.runs}"
        for each in results.test["differences"][kind]
        if each["figures"]["f1"]["runs"] < results.runs
    ]
    note = f"\n\nRuns in which F1 has a value for both: {'; '.join(fewer)}."
    return text + note * bool(fewer)


def with_interval(difference: dict, digits: int) -> str:
    if difference["mean"] is None:
        return "none"
    mean = signed(difference["mean"], digits)
    if difference["low"] is None:
        return f"{mean} (no interval)"
    return f"{mean} ({interval(difference, digits)})"


def interval(difference: dict, digits: int) -> str:
    return f"{signed(difference['low'], digits)} to {signed(difference['high'], digits)}"


def side(difference: dict) -> str:
    """Above 0, below 0, around 0 (also if the interval only touches it), or unknown."""
    low, high = difference["low"], difference["high"]
    if low is None:
        return "unknown"
    return "above" if low > 0 else "below" if high < 0 else "around"


def checked_side(difference: dict) -> str:
    where = side(difference["figures"]["f1"])
    if difference["adds_to_f1"] != (where == "above"):
        raise SystemExit(f"{evaluate.TEST} contradicts itself: adds_to_f1 and the interval of F1.")
    return where


def answer(difference: dict) -> str:
    """For the present values, where the two systems differ in the score alone."""
    first, second = difference["first"], difference["second"]
    said = {
        "above": "the score adds to F1",
        "below": "the score does not add to F1, but lowers it",
        "around": "it is not shown that the score adds to F1, nor that it lowers it",
        "unknown": "there are too few runs with a value for an answer",
    }[checked_side(difference)]
    return f"**{first} against {second}: {said}.** {reason(difference)}{extra(difference)}"


def comparison(results: Results, difference: dict) -> str:
    """For the chosen values, where they can differ in more."""
    first, second = difference["first"], difference["second"]
    said = {
        "above": f"{first} has the higher F1",
        "below": f"{first} has the lower F1",
        "around": "no difference in F1 is shown",
        "unknown": "there are too few runs with a value for an answer",
    }[checked_side(difference)]
    ours, theirs = (results.chosen_values(name) for name in (first, second))
    other = [VALUES[name] for name in theirs if ours[name] != theirs[name]]
    also = (
        f" The two also differ in a limit ({listed(other)}), so this is more than the effect of "
        "the score."
        if other
        else " Their rules have the same limits, so the two differ in the score alone."
    )
    return f"**{first} against {second}: {said}.** {reason(difference)}{extra(difference)}{also}"


def reason(difference: dict) -> str:
    figures = difference["figures"]["f1"]
    where = side(figures)
    if where == "unknown":
        return ""
    words = {"above": "lies wholly above 0", "below": "lies wholly below 0", "around": "includes 0"}
    return f"The interval for F1, {interval(figures, 3)}, {words[where]}. "


def extra(difference: dict) -> str:
    first, second = difference["first"], difference["second"]
    found, alarms = (difference["figures"][name]["mean"] for name in ("tp", "fp"))
    return (
        f"On average, {first} found {more_or_fewer(found, 'copied packs')} in a run {than(found)} "
        f"{second}, and warned about {more_or_fewer(alarms, 'honest packs')}."
    )


def more_or_fewer(mean: float, what: str) -> str:
    if mean == 0:
        return f"as many {what}"
    return f"{number(abs(mean), 1)} {'more' if mean > 0 else 'fewer'} {what}"


def than(mean: float) -> str:
    return "than" if mean else "as"


# --- Values ---


def chosen_values(results: Results) -> list[str]:
    figures = ("tp", "fp", *RATES)
    return [
        heading(results, "Present and chosen values"),
        "On other runs, the tuning seeds, every combination of some limits was tried. For each "
        "system, the one with the highest mean F1 was chosen and stored before the test seeds were "
        "used. The application still has the present values.",
        table(
            ["System", "Values", *(NAMES[name] for name in figures)],
            [
                [
                    results.title(name),
                    kind.capitalize(),
                    *(results.figure(name, each, kind) for each in figures),
                ]
                for name in evaluate.TUNED
                for kind in ("present", "chosen")
            ],
        ),
        heading(results, "How the values were chosen", 3, tuning=True),
        "These means of F1 come from the runs on which the values were chosen, so they favour the "
        "chosen ones. They are no result.",
        choice_table(results),
        edges(results),
    ]


def tried(results: Results, system: str) -> dict[str, list[float]]:
    """Every number that was tried for each value of the system, from the lowest on."""
    combinations = results.tuning["systems"][system]["combinations"]
    return {
        name: sorted({each[name] for each in combinations})
        for name in combinations[0]
        if name != "mean_f1"
    }


def choice_table(results: Results) -> str:
    rows = []
    for name in evaluate.TUNED:
        system = results.tuning["systems"][name]
        for kind in ("present", "chosen"):
            values = plain(system[kind]["values"])
            cells = [f"{values[each]:g}" if each in values else "–" for each in VALUES]
            mean = number(system[kind]["mean_f1"], 3)
            rows.append([f"{name}: {system['title']}", kind.capitalize(), *cells, mean])
    every = {
        name: numbers for each in evaluate.TUNED for name, numbers in tried(results, each).items()
    }
    rows.append(["Tried", "", *(", ".join(f"{n:g}" for n in every[name]) for name in VALUES), ""])
    return table(["System", "Values", *VALUES.values(), "Mean F1"], rows)


def edges(results: Results) -> str:
    """A better value may lie beyond the lowest or the highest that was tried."""
    found = []
    for system in evaluate.TUNED:
        values = plain(results.tuning["systems"][system]["chosen"]["values"])
        for name, numbers in tried(results, system).items():
            if values[name] in (numbers[0], numbers[-1]):
                end = "lowest" if values[name] == numbers[0] else "highest"
                found.append(f"{system}, {VALUES[name]} {values[name]:g} ({end})")
    if not found:
        return "No chosen value is the lowest or the highest that was tried."
    return (
        f"At an edge of what was tried: {'; '.join(found)}. A better value may lie beyond. The "
        "list of values was fixed in the plan and was not widened."
    )


# --- Variations ---


def case_name(case: dict) -> str:
    return percent(case["value"]) + " (present)" * ("is_present" in case)


def variations(results: Results) -> list[str]:
    parts = [
        heading(results, "Other assumptions, with the present values"),
        "One assumption at a time was changed, on the same seeds. The values and the score's model "
        "stayed the same. If the share of attacks without a known code changes, the other two "
        "kinds keep their proportion. If fewer packs are copied, the same number of false alarms "
        "weighs more in the precision.",
        image(f1_by_variation(results)),
    ]
    for name in ("f1", "precision", "recall", "false_alarm_rate"):
        parts += [
            heading(results, f"{NAMES[name]} under other assumptions", 3),
            table(
                ["Assumption", "Value", *SYSTEMS],
                [
                    [
                        title,
                        case_name(case),
                        *(results.varied(each, case, system, name) for system in SYSTEMS),
                    ]
                    for each, title in ASSUMPTIONS.items()
                    for case in results.cases(each)
                ],
            ),
        ]
    words = {
        "above": "adds to F1",
        "below": "lowers F1",
        "around": "not shown",
        "unknown": "too few runs",
    }
    rows = []
    for each, title in ASSUMPTIONS.items():
        for case in results.cases(each):
            cells = [
                f"{with_interval(pair['figures']['f1'], 3)}: {words[checked_side(pair)]}"
                for pair in case["differences"]
            ]
            rows.append([title, case_name(case), *cells])
    pairs = [
        f"{pair['first']} minus {pair['second']}" for pair in results.test["differences"]["present"]
    ]
    return [
        *parts,
        heading(results, "Does the score add to F1 under other assumptions?", 3),
        "Mean difference in F1, its 95 % interval, and the answer by the same rule as above.",
        table(["Assumption", "Value", *pairs], rows),
    ]


def how_it_was_made(results: Results) -> list[str]:
    versions = ", ".join(
        f"{name} {each}" for name, each in results.test["made_with"]["versions"].items()
    )
    return [
        heading(results, "How this file was made"),
        "`bash app.sh evaluate tables` made this file and the charts from two files, whose SHA-256 "
        "values are below. They hold every figure of every run. `--check` makes all of it again "
        f"and compares every byte. The runs were made with {versions}.",
        table(
            ["File", "SHA-256"],
            [[f"`{n}`", f"`{each}`"] for n, each in results.hashes.items()],
        ),
        "Equal bytes were tried on one computer only. On another one, this file should be the "
        "same. The charts can differ in a few bytes, because processors round differently, "
        "and `--check` then names them. Look at such a chart: its numbers must be those of the "
        "table.",
    ]


# --- Charts ---


def all_charts(results: Results) -> list[Chart]:
    return [
        each(results)
        for each in (precision_and_recall, false_alarms, recall_by_attack, f1_by_variation)
    ]


def bar(figure: Figure, **more) -> Bar:
    return Bar(figure.mean, figure.smallest, figure.largest, figure.text(), **more)


def chart(
    results: Results,
    file: str,
    title: str,
    panels: dict[str, list[list[tuple[Figure, dict]]]],
    **more,
) -> Chart:
    figures = [figure for rows in panels.values() for row in rows for figure, _ in row]
    note = "Bar and number: mean of the runs. Thin line: from the smallest to the largest run."
    return Chart(
        file=file,
        title=f"{trial(results)}{title}, simulated packs",
        subtitle=f"{seeds_and_runs(results.seeds).capitalize()} of "
        f"{results.test['packs_per_run']} packs each. Present values.",
        rows=tuple(results.title(name) for name in SYSTEMS),
        panels=tuple(
            Panel(name, tuple(tuple(bar(each, **how) for each, how in row) for row in rows))
            for name, rows in panels.items()
        ),
        note=" ".join(filter(None, [note, more.pop("note", ""), fewer_runs(figures, True)])),
        **more,
    )


def simple(results: Results, names: dict[str, str]) -> dict[str, list]:
    """A panel for each figure, with one bar for each system."""
    return {
        title: [[(results.figure(system, name), {})] for system in SYSTEMS]
        for title, name in names.items()
    }


def precision_and_recall(results: Results) -> Chart:
    names = {
        "Precision: warnings that were right": "precision",
        "Recall: copied packs that were found": "recall",
    }
    return chart(
        results,
        "precision-and-recall",
        "Precision and recall of the five systems",
        simple(results, names),
        axis="Share, from 0 to 1",
        top=1,
    )


def false_alarms(results: Results) -> Chart:
    names = {"Of all honest packs": "false_alarm_rate", "Of the checked honest packs": CHECKED[1]}
    panels = simple(results, names)
    largest = max(each.largest or 0 for rows in panels.values() for [(each, _)] in rows)
    return chart(
        results,
        "false-alarm-rate",
        "False alarm rate of the five systems",
        panels,
        axis="Share of honest packs with a warning",
        top=round_up(largest),
    )


def round_up(largest: float) -> float:
    """The end of an axis: 1, 2 or 5 times a power of ten, and never above 1."""
    if largest == 0:
        return 1
    power = 10.0 ** floor(log10(largest))
    return min(1.0, next(round(n * power, 9) for n in (1, 2, 5, 10) if n * power >= largest))


def recall_by_attack(results: Results) -> Chart:
    names = {title: f"recall_by_attack.{attack}" for attack, title in ATTACKS.items()}
    return chart(
        results,
        "recall-by-attack",
        "Recall by kind of attack",
        simple(results, names),
        axis="Share of the copied packs that were found, from 0 to 1",
        top=1,
    )


def f1_by_variation(results: Results) -> Chart:
    panels = {
        title: [
            [
                (
                    results.varied(name, case, system, "f1"),
                    {"name": percent(case["value"]), "strong": "is_present" in case},
                )
                for case in results.cases(name)
            ]
            for system in SYSTEMS
        ]
        for name, title in ASSUMPTIONS.items()
    }
    return chart(
        results,
        "f1-by-assumption",
        "F1 under other assumptions",
        panels,
        axis="F1, from 0 to 1",
        top=1,
        note="Dark: the present assumption.",
    )
