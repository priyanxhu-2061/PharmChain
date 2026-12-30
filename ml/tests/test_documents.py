"""The figures in the texts about the evaluation: results/README.md, results/decision.md, and the
parts of README.md and of the design that tell of it. Each figure must be that of the stored
results.

How it works: "said" makes pieces of these texts from the stored results. Each must stand in its
text word for word. Then no digit and no number word from "three" on may be left that is in none of
the pieces, but for the names in NAMES. So a wrong figure fails, and so does a new one without a
source. What has no source in a file, such as a rule of the method, is in FIXED and is only kept
from changing unnoticed. "One" and "two" are too common to be looked for.

Line breaks and bold type do not count. Results are only read here, and nothing is simulated.
"""

import importlib.util
import json
import re
import sys
import tomllib
from dataclasses import asdict

import pytest

import evaluate
import measures
import simulate
import tables
import train
from app.detection import rules

ROOT = evaluate.ROOT
RESULTS, DECISION = "results/README.md", "results/decision.md"
README, DESIGN = "README.md", "docs/superpowers/specs/2026-12-23-medishield-design.md"

# Where a part begins, and what comes after it. The whole file if there is none.
PARTS = {
    RESULTS: [],
    DECISION: [],
    README: [
        ("| **Not known** |", "| **Future** |"),
        ("**The simulated behaviour is invented.**", "```bash\nbash app.sh test-ml"),
        ("Do not train because of a result", "### Check a pack with a phone"),
        ("### What the evaluation shows", "### Times of the running system"),
        ("Clone detection:\n", "- A copied pack whose code is unknown"),
    ],
    DESIGN: [
        ("- **Training**", "**The simulated behaviour is the project's own invention.**"),
        ("### Clone detection experiment", "## 13. User interface"),
        ("**Changes made in Phase 7", "**Contribution statement.**"),
    ],
}

WORDS = (
    ""
    "three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|sixty|"
    "hundred|thousand|half|third|quarter|twice|double"
)
FIGURE = re.compile(rf"\d+(?:[.,]\d+)*|\b(?:{WORDS})\b", re.I)
# Names with a number in them. They are no figures.
NAMES = re.compile(
    r"\bR[1-7]\b|\bF1 to F10\b|\bF1\b|\bN1 to N6\b|\bS1 to S7\b|\bPhase [1-8]\b|\bQuestion [12]\b"
    r"|\bsections?\s+\d+(?: to \d+)?|\b95 % interval\b|\b95th percentile\b"
    r"|\bSHA-256\b|\bscikit-learn 1\.10\.0\b"
)


# --- The stored results ---


def load_measure_tables():
    """test/measure_tables.py, which makes the tables of the times. No package has it."""
    spec = importlib.util.spec_from_file_location(
        "measure_tables", ROOT / "test" / "measure_tables.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look for it there
    spec.loader.exec_module(module)
    return module


times = load_measure_tables()


@pytest.fixture(scope="module")
def detection():
    return tables.Results(
        *((ROOT / name).read_bytes() for name in (evaluate.TUNING, evaluate.TEST))
    )


@pytest.fixture(scope="module")
def speed():
    return json.loads((ROOT / "results/performance/cloud-4cpu.json").read_text())


def level(speed, part, at_once=1, size=None, pack=None):
    [found] = [
        each
        for each in speed["levels"]
        if (each["part"], each["at_once"], each["pack"]) == (part, at_once, pack)
        and size in (None, each["size"])
    ]
    return times.summary(found)


def change(detection, system, name, kinds=("chosen", "present"), other=None):
    """The mean difference of a system with two kinds of values, or of two systems."""
    first, second = (
        detection.test["results"][kind][each]["all"]["each_run"][name]
        for kind, each in zip(kinds, (system, other or system), strict=True)
    )
    return asdict(measures.difference(first, second))


def table(head, rows):
    return "\n".join(f"| {' | '.join(row)} |" for row in [head, ["---"] * len(head), *rows])


# --- The texts ---


def plain(text):
    # A table may have the line below its head with or without spaces.
    text = re.sub(r"\|(?: ?-{3,} ?\|)+", "|---|", text)
    return " ".join(text.replace("**", "").split())


def parts_of(document, text):
    """The parts that tell of the evaluation, and what is left without them."""
    if not PARTS[document]:
        return text, ""
    inside, outside = [], text
    for start, end in PARTS[document]:
        assert text.count(start) == 1, f"{document}: not once: {start}"
        first = text.index(start)
        part = text[first : text.index(end, first)]
        assert outside.count(part) == 1, f"{document}: parts overlap at {start}"
        inside.append(part)
        outside = outside.replace(part, "\n")
    return "\n".join(inside), outside


def faults(document, text, pieces):
    """What is wrong with the figures of this text. Empty if nothing is."""
    inside, _ = parts_of(document, text)
    # The numbers of headings and of lists.
    said = plain(re.sub(r"^(#+ |)\d+\. ", r"\1", inside, flags=re.M))
    covered = [match.span() for match in NAMES.finditer(said)]
    found = []
    for piece in map(plain, pieces):
        places = [
            match.span()
            for match in re.finditer(rf"(?<![\w.,−+]){re.escape(piece)}(?!\w|[.,]\d)", said)
        ]
        if not places:
            found.append(f"not said: {piece}")
        covered += places
    for match in FIGURE.finditer(said):
        if not any(start <= match.start() and match.end() <= end for start, end in covered):
            around = said[max(0, match.start() - 50) : match.end() + 30]
            found.append(f"no source for {match[0]}: ...{around}...")
    return found


def main_rows(detection, titles):
    names = ("tp", "fp", "precision", "recall", "f1")
    return [
        [titles.get(each, detection.title(each))]
        + [detection.figure(each, name).text() for name in names]
        for each in tables.SYSTEMS
    ]


def main_table(detection, first, second, **titles):
    head = ["System", first, second, "Precision", "Recall", "F1"]
    return table(head, main_rows(detection, titles))


def said(detection, speed):
    """Pieces of each text, made from the stored results."""
    d = detection
    results, decision, readme, design = [], [], [], []

    def f(system, name, kind="present", severity="all"):
        return d.figure(system, name, kind, severity).text()

    # --- The set-up ---
    assumed = simulate.load()
    share = tables.percent
    training = json.loads((ROOT / "backend/app/detection/model.json").read_text())["training"]
    trained, limit = training["seeds"], train.LIMIT_PERCENTILE
    model_limit = json.loads((ROOT / "backend/app/detection/model.json").read_text())["limit"]
    tuned, tested = (evaluate.span(each["seeds"]) for each in (d.tuning, d.test))
    kept = {name: evaluate.span(simulate.seeds(name)) for name in ("tuning", "test")}
    packs, runs = d.test["packs_per_run"], d.runs
    copied, honest = d.packs("copied").text(), d.packs("honest").text()
    attacks = {name: share(each) for name, each in assumed.attacks.items()}
    tries = {name: len(each["combinations"]) for name, each in d.tuning["systems"].items()}
    span_of_training = f"seeds {trained[0]} to {trained[-1]}"
    unused = simulate.seeds("test")[runs : 2 * runs]

    results += [
        f"Each run has {packs} packs, and each pack is copied with a chance of "
        f"{share(assumed.copied_packs)}. Of the buyers, {share(assumed.buyers_who_check)} check",
        f"without knowing the scratch code ({attacks['LABEL_ONLY']} of the attacks)",
        f"after the code was used ({attacks['CODE_COPIED_AFTER_USE']})",
        f"a copy is checked first ({attacks['COPY_CHECKED_FIRST']})",
        f"The score was trained on the {span_of_training}.",
        f"On the tuning seeds {tuned}, {tries['D']} combinations of three limits were tried "
        "for the system D",
        f"Only then were the test seeds {tested} used, once",
        f"every figure is the mean of {runs} runs with the test seeds",
        f"Main result (simulated packs, seeds {tested}, {runs} runs)",
        f"a run had {copied} copied packs and {honest} honest ones. Somebody checked a copy of "
        f"{d.packs('copied_with_a_checked_copy').text()} of the copied packs, and "
        f"{d.packs('honest_and_checked').text()} of the honest packs were checked",
        f"{runs} runs show only the spread by chance",
        f"more than about {evaluate.SALE_AGE_DAYS} days after the sale",
        f"the {share(assumed.sale_not_recorded)} of honest packs without a recorded sale",
    ]
    assert len(d.tuning["systems"]["D"]["present"]["values"]) == 3
    about_runs = (
        f"means of {runs} runs with {packs} packs each, of which about {copied} were copied"
    )
    decision += [
        about_runs,
        f"such as {unused[0]} to {unused[-1]}",
    ]
    readme += [
        f"{training['rows']:,} simulated packs from the {span_of_training}, scikit-learn "
        f"{training['scikit_learn']}, limit {model_limit:.3f}. The limit is the "
        f"{limit}th percentile",
        f"on the seeds {kept['tuning']} or {kept['test']}: these are kept for tuning and for the "
        "test",
        f"The test seeds {tested} were used on 30 December 2026",
        f"on the seeds {tuned}: results/detection/tuning.json",
        f"on the seeds {tested}: results/detection/test.json",
        f"Means of {runs} runs with {packs} packs each, about {copied} of them copied",
        f"{f('E', 'fp')} of {honest} honest packs got a warning, and {f('E', 'fn')} of {copied} "
        "copied packs got none",
        f"more than about {evaluate.SALE_AGE_DAYS} days after the sale are nearly always those of "
        f"copies ({assumed.late_first_check_within_days} + {assumed.check_again_within_days} days",
    ]
    design += [
        f"{training['rows']:,} packs from the {span_of_training}, 100 trees of 256 samples, random "
        f"state {training['random_state']}, scikit-learn {training['scikit_learn']}",
        f"Limit: {model_limit:.3f}, the {limit}th percentile of the scores",
        f"simulated packs, seeds {tested}, means of {runs} runs with {packs} packs each, about "
        f"{copied} of them copied",
        f"with the test seeds {tested}, because they are used up",
        f"{runs} runs show the spread by chance",
        f"for the first {tables.listed([str(each) for each in measures.FIRST_PACKS])} packs of the "
        "list",
    ]

    # --- The main results ---
    results.append(main_table(d, "Copied packs found (TP)", "Honest packs warned about (FP)"))
    for text, titles in (
        (readme, {"E": f"{d.title('E')}, the application as it is"}),
        (design, {}),
    ):
        text.append(main_table(d, "Copied packs found", "Honest packs warned about", **titles))
    fewer_than_half = (
        f"fewer than half of the warned packs were copied (precision {f('E', 'precision')})"
    )
    results += [
        f"D found {f('D', 'tp')} copied packs and B {f('B', 'tp')}, but D warned about "
        f"{f('D', 'fp')} honest packs and B about {f('B', 'fp')}",
        fewer_than_half,
        f"that somebody checked, a share of {f('E', 'false_alarm_rate_if_checked')} got a warning",
    ]
    readme.append("more than half of the warned packs were honest")

    # --- The score ---
    pairs = d.test["differences"]["present"]
    results.append(
        table(
            [
                "Mean difference, with its 95 % interval",
                "In F1",
                "Extra copied packs found",
                "Extra honest packs warned about",
            ],
            [
                [
                    f"{each['first']} minus {each['second']}",
                    tables.with_interval(each["figures"]["f1"], 3),
                    *(tables.signed(each["figures"][name]["mean"], 1) for name in ("tp", "fp")),
                ]
                for each in pairs
            ],
        )
    )
    place = measures.FIRST_PACKS[0]
    ordered, unordered = (
        f("E", f"{name}.{place}.copied")
        for name in ("first_in_list", "first_in_list_without_score")
    )
    results.append(
        f"of the first {place} packs, {ordered} were copied when the score was part of the order, "
        f"and {unordered} when it was not"
    )
    decision.append(
        f"{ordered} of the first {place} packs were copied, and without it {unordered} "
        "(present values)"
    )
    (e_d, c_b) = (each["figures"]["f1"] for each in pairs)
    design.append(
        f"The mean difference is {tables.signed(e_d['mean'], 3)} for E minus D (95 % interval "
        f"{tables.interval(e_d, 3)}) and {tables.signed(c_b['mean'], 3)} for C minus B "
        f"({tables.interval(c_b, 3)})"
    )

    # --- Other results ---
    attack = [f("E", f"recall_by_attack.{name}") for name in tables.ATTACKS]
    middle = [f("D", name, severity="medium_or_above") for name in ("tp", "fp", "f1")]
    results += [
        f"E found a share of {attack[0]} of the packs whose label alone was copied, {attack[1]} of "
        f"those copied with the code after its use, and {attack[2]} of those of which",
        f"They then found {middle[0]} copied packs, warned about {middle[1]} honest ones and had "
        f"an F1 of {middle[2]}. This is below the {f('B', 'f1')} of B",
        f"E needed {f('E', 'checks_of_copies')} checks of copies on average until its warning, and "
        f"B {f('B', 'checks_of_copies')}",
        f"{f('E', 'by_luck')} of the {f('E', 'tp')} copied packs that E warned about",
        f"E did not warn about {f('E', 'fn')} copied packs in a run",
    ]
    words = {
        "copied_packs": "{} of the packs are copied",
        "buyers_who_check": "{} of the buyers check",
        "LABEL_ONLY": "{} of the attacks are without a known code",
    }
    rows = [["As above", *(f(each, "f1") for each in "BCDE")]]
    for name, sentence in words.items():
        for case in d.cases(name):
            if not case.get("is_present"):
                f1 = [d.varied(name, case, each, "f1").text() for each in "BCDE"]
                rows.append([sentence.format(share(case["value"])), *f1])
    results.append(table(["Assumption", *"BCDE"], rows))
    results.append("When 10 % of the buyers check, no effect is shown")

    # --- Present and chosen values ---
    values = {
        "present": {each: tables.plain(d.test["values"]["present"][each]) for each in "BCDE"},
        "chosen": {each: d.chosen_values(each) for each in "BCDE"},
    }

    def value(kind, system, name):
        return f"{values[kind][system][name]:g}" if name in values[kind][system] else "–"

    results.append(
        table(
            ["System", "Values", *tables.VALUES.values(), "TP", "FP", "F1"],
            [
                [
                    d.title(each),
                    kind.capitalize(),
                    *(value(kind, each, name) for name in tables.VALUES),
                    *(f(each, name, kind) for name in ("tp", "fp", "f1")),
                ]
                for each in "BCDE"
                for kind in ("present", "chosen")
            ],
        )
    )
    design.append(f"For E it was {f('E', 'f1', 'chosen')} against {f('E', 'f1')}")

    def against_today(system, kind):
        found, alarms = (
            tables.signed(change(d, system, name, (kind, "present"), "E")["mean"], 1)
            for name in ("tp", "fp")
        )
        return f"{found} copies, {alarms} false alarms"

    choices = [
        ("as today", "present", "E"),
        ("gives no alert", "present", "D"),
        ("as today", "chosen", "E"),
        ("gives no alert", "chosen", "D"),
    ]
    decision.append(
        table(
            [
                "Anomaly score",
                "Rule values",
                "Copied packs found",
                "False alarms",
                "F1",
                "Compared with today",
            ],
            [
                [score, kind, *(f(system, each, kind) for each in ("tp", "fp", "f1"))]
                + ["–" if (score, kind) == choices[0][:2] else against_today(system, kind)]
                for score, kind, system in choices
            ],
        )
    )
    names = {
        "wrong_codes": f"R3: wrong codes in {rules.WRONG_CODE_HOURS} hours",
        "devices": "R4: devices",
        "scans": f"R5: scans in {rules.SCAN_MINUTES} minutes",
        "score_percentile": "Limit of the score (percentile)",
    }
    decision.append(
        table(
            ["Value", "Present", "Chosen, with score", "Chosen, without"],
            [
                [
                    title,
                    value("present", "E", name),
                    value("chosen", "E", name),
                    value("chosen", "D", name),
                ]
                for name, title in names.items()
            ],
        )
    )
    more = {name: tables.signed(change(d, "D", name)["mean"], 1) for name in ("tp", "fp")}
    extra = {name: tables.number(pairs[0]["figures"][name]["mean"], 1) for name in ("tp", "fp")}
    decision += [
        f"Without the score: {more['tp']} copies and {more['fp']} false alarms",
        f"The score found {extra['tp']} more copies in a run, but gave {extra['fp']} more "
        "false alarms",
    ]

    # --- Times ---
    shown, rate = times.shown, times.rate
    asked = [
        *(("Sale of a pack", "sale", None, each) for each in (1, 8, 16)),
        *(("Use of a scratch code", "use", None, each) for each in (1, 16)),
        *(("Check of a label, unused pack", "check", "unused", each) for each in (1, 8, 32)),
    ]
    rows = []
    for title, part, pack, at_once in asked:
        one = level(speed, part, at_once, pack=pack)
        rows.append(
            [title, str(at_once), f"{shown(one.median)} ms", f"{shown(one.p95)} ms"]
            + [rate(one.per_second)]
        )
    results.append(
        table(
            ["Request", "At the same time", "Median", "95th percentile", "Complete in a second"],
            rows,
        )
    )
    sale, crowd = (shown(level(speed, "sale", each).median) for each in (1, 16))
    check, busy = (shown(level(speed, "check", each, pack="unused").median) for each in (1, 32))
    [alone] = {each["pack"] for each in speed["levels"] if each["part"] == "alone"}
    computer, block = speed["computer"], speed["block"]
    seconds, writes = f"{block['seconds']:g}", block["transactions"]
    unjudged = f"{speed['not_judged']} of {speed['planned']['rows']['scan_records']}"
    judged = [shown(level(speed, "judge", size=each).median) for each in (1, 500)]
    many = [
        level(speed, "check", each, pack=pack).per_second
        for each in (4, 8, 16, 32)
        for pack in ("unused", "used")
    ]
    one_computer = (
        f"one cloud computer with {computer['processors']} processors, which runs all four"
    )
    results += [
        f"about {round(level(speed, 'sale').median / 1000)} s for a single write and less than 0.1 "
        "s for a single check",
        f"The complete run took {speed['minutes']} minutes at commit `{speed['commit'][:7]}`, "
        f"on a cloud computer with {computer['processors']} processors and "
        f"{computer['memory_gib']} GiB",
        f"closes it after {seconds} s, or as soon as it holds {writes} writes. A single write "
        f"therefore waits for the {seconds} s to pass. With 16 at the same time",
        "8 at the same time do not fill a block and wait as long as one",
        f"The 95th percentile stays above {seconds} s",
        f"from 4 at the same time on, between {min(many):.0f} and {max(many):.0f} were complete in "
        "a second",
        f"had a median of {shown(level(speed, 'alone', pack=alone).median)} ms",
        f"{speed['not_judged']} of the {speed['planned']['rows']['scan_records']} checks in this "
        "run",
    ]
    readme += [
        f"Times on {one_computer} organisations: a single sale took {sale} ms (median), because a "
        f"block closes only after {seconds} s or with {writes} writes, and a single check of a "
        f"label {check} ms. With 32 checks at the same time the median was {busy} ms. In that run, "
        f"{unjudged} checks were answered",
    ]
    design += [
        f"on {one_computer} organisations. A single sale took {sale} ms (median): the ledger "
        f"closes a block after {seconds} s or with {writes} writes",
        f"With 16 sales at the same time the median was {crowd} ms",
        f"A single check of a label took {check} ms, and {busy} ms with 32 at the same time",
        f"without the pack being judged, {unjudged} in this run",
        f"Judging a pack took {judged[0]} ms with one check and {judged[1]} ms with 500",
    ]
    return {RESULTS: results, DECISION: decision, README: readme, DESIGN: design}


# What no result decides: rules of the method, counts of things in the text, commits, dates.
FIXED = {
    RESULTS: [
        "Three questions were asked",
        "with many more false alarms. The anomaly score lowers F1 | 1 to 3 |",
        "less than 0.1 s for a single check | 4 |",
        "(tests/tables.md) | 5 |",
        "There are three kinds of attack",
        "Five systems judge the same packs",
        "| D: All rules | R1 to R6 | yes |",
        "Its result of 0 is expected",
        "2 TP / (2 TP + FP + FN)",
        "Three separate groups of seeds were used",
        "with the program of commit `5957c44`. The results were committed as `ed4a82a`",
        "(Student's t) is above 0",
        "At most four devices see an honest pack in the simulation, and all four together",
        "a difference in F1 of less than 0.02",
        "Four organisations share one computer",
        "its limit of 5 checks a second for one address",
        "The first three compare every byte",
        "four charts",
    ],
    DECISION: [
        "a difference can be 0.1 away from the columns",
        "Goal 3 of the design",
    ],
    README: [
        "compares five systems, from a serial lookup",
        "four charts, each as SVG and as PNG for a page in A4",
        "this does not mean that 1 % of the checks of honest buyers are above it",
    ],
    DESIGN: [
        # The plan of the experiment, as it was approved.
        "over at least 30 seeds",
        'This is not "1 % of checks"',
        "approved them on 2026-12-30",
        "one computer that runs all four organisations and the measuring program",
    ],
}


@pytest.fixture(scope="module")
def pieces(detection, speed):
    made = said(detection, speed)
    return {name: made[name] + FIXED[name] for name in made}


def text_of(document):
    return (ROOT / document).read_text(encoding="utf-8")


@pytest.mark.parametrize("document", PARTS)
def test_every_figure_has_its_source(document, pieces):
    assert faults(document, text_of(document), pieces[document]) == []


@pytest.mark.parametrize("document", PARTS)
def test_every_piece_says_what_its_figures_are(document, pieces):
    """A bare number could stand anywhere."""
    for piece in pieces[document]:
        assert len(re.findall(r"[A-Za-z]{2,}", piece)) >= 2, piece


@pytest.mark.parametrize("document", PARTS)
def test_any_single_figure_that_is_changed_is_noticed(document, pieces):
    """Every one, each time with all others as they are. A name with a number is no figure."""
    text = text_of(document)
    inside, _ = parts_of(document, text)
    # A list or heading may be numbered again.
    free = [match.span() for match in NAMES.finditer(inside)]
    free += [match.span() for match in re.finditer(r"^(?:#+ )?\d+\. ", inside, re.M)]
    changed = 0
    for match in FIGURE.finditer(inside):
        if any(start < match.end() and match.start() < end for start, end in free):
            continue
        other = "seventeen" if match[0].isalpha() else _another(match[0])
        wrong = inside[: match.start()] + other + inside[match.end() :]
        assert _faults_inside(wrong, pieces[document], document), (match[0], match.start())
        changed += 1
    assert changed >= 15


def _another(figure):
    """With another last digit."""
    return figure[:-1] + str((int(figure[-1]) + 1) % 10)


def _faults_inside(inside, some, document):
    """As faults(), for the parts alone."""
    kept = PARTS[document]
    PARTS[document] = []
    try:
        return faults(document, inside, some)
    finally:
        PARTS[document] = kept


@pytest.mark.parametrize(
    "new",
    [
        "The recall was 0.865.",
        "E found 85.6 copied packs.",
        "It finds 99 % of all copies.",
        "Nine systems were compared.",
        "A check takes 44 ms.",
    ],
)
@pytest.mark.parametrize("document", PARTS)
def test_a_new_figure_without_a_source_is_noticed(document, new, pieces):
    """Also if the same figure is right in another sentence."""
    inside, _ = parts_of(document, text_of(document))
    assert _faults_inside(f"{inside}\n\n{new}\n", pieces[document], document)


def results_in(text):
    """What reads like a figure of the evaluation: a share with three digits, or a number with a
    point in a line on packs, false alarms or F1. No version of a program is one."""
    number = r"(?<![\d.])\d+\.\d+(?!\d|\.\d)"
    about = r"copied packs|honest packs|false alarm|precision|\bF1 (?:of|was|score)"
    found = re.findall(r"(?<![\d.])[01]\.\d{3}(?!\d|\.\d)", text)
    return found + [
        line for line in text.splitlines() if re.search(about, line) and re.search(number, line)
    ]


@pytest.mark.parametrize("document", [README, DESIGN])
def test_no_result_stands_outside_the_parts_that_are_compared(document):
    _, outside = parts_of(document, text_of(document))
    # Versions of packages.
    outside = outside.replace("| FastAPI / SQLAlchemy / Alembic | 0.168 / 2.1 / 1.20 | |", "")
    assert results_in(outside) == []
    for new in ("The recall is 0.865.", "E found 85.6 copied packs.", "It had an F1 of 0.61."):
        assert results_in(f"{outside}\n{new}\n")


# --- What the sentences claim without a figure ---


def test_what_the_texts_say_in_words_is_so(detection, speed):
    d = detection

    def mean(system, name, kind="present", severity="all"):
        return d.figure(system, name, kind, severity).mean

    # "Fewer than half of the warned packs were copied", "more than half were honest".
    assert mean("E", "precision") < 0.5
    # "By F1, B is better than D", and with few buyers D is "clearly better".
    assert mean("B", "f1") > mean("D", "f1")
    [few] = [each for each in d.cases("buyers_who_check") if each["value"] == 0.1]
    f1 = {each: few["results"][each]["all"]["each_run"]["f1"] for each in "BD"}
    assert measures.difference(f1["D"], f1["B"]).low > 0
    # "The score lowers F1", but for no effect shown when 10 % of the buyers check.
    for case in [{"differences": d.test["differences"]["present"]}, *d.test["variations"]]:
        around = (case.get("assumption"), case.get("value")) == ("buyers_who_check", 0.1)
        for each in case["differences"]:
            assert tables.side(each["figures"]["f1"]) == ("around" if around else "below")
    # "The chosen values gave a higher F1 for every system", and "at least one at an edge".
    tried = tomllib.loads((ROOT / "ml/evaluation.toml").read_text())["values"]
    for system in "BCDE":
        assert change(d, system, "f1")["low"] > 0
        assert any(
            value in (min(tried[name]["tried"]), max(tried[name]["tried"]))
            for name, value in d.chosen_values(system).items()
        )
    # "The score alone warned about no pack at such an age."
    for system in "CE":
        for kind in evaluate.KINDS:
            assert not any(d.each_run(system, f"only_score.{kind}.above_210_days"))
    # "Only narrowly".
    assert 0 < mean("B", "f1") - mean("D", "f1", severity="medium_or_above") < 0.02
    # R6, R1 and R2, the ordinary behaviour, are behind "most false alarms".
    others = sum(mean("D", f"packs_by_rule.{rule}.honest") for rule in ("R3", "R4", "R5"))
    assert others < 0.1 * mean("D", "fp")
    # Times: "less than 0.1 s", "8 wait as long as one", "the median falls", "stays above 2 s".
    alone, eight, sixteen = (level(speed, "sale", each) for each in (1, 8, 16))
    assert level(speed, "check", pack="unused").median < 100
    assert alone.median <= eight.median < 1.1 * alone.median
    assert sixteen.median < alone.median / 2 and sixteen.p95 > 2000
    # The application is "unchanged": its values are the present ones.
    present = {name: each["present"] for name, each in tried.items()}
    assert (rules.WRONG_CODES, rules.DEVICES, rules.SCANS, train.LIMIT_PERCENTILE) == tuple(
        present[name] for name in ("wrong_codes", "devices", "scans", "score_percentile")
    )


@pytest.mark.parametrize(
    "limit",
    [
        "The project itself invented how buyers and copies behave",
        "The same people wrote the rules and the simulation, and the present values of the "
        "rules were already known",
        "are nearly always those of copies",
        "The sale of a pack whose code was copied is never recorded late",
        "A pack counts as found even if a buyer's own second phone caused the warning",
        "checks that are answered without the pack being judged",
        "the closing of a case",
        "Four organisations share one computer",
        "It makes F1 worse, both in E against D and in C against B",
        "chosen after the results were known",
        "The list of values was fixed in the plan and was not widened",
        "Whoever changes the system because of these results cannot prove the change with the "
        "same seeds",
        "They are not the accuracy of MediShield in the real world, and no detection is complete",
    ],
)
def test_the_results_name_their_limits(limit):
    assert limit in plain(text_of(RESULTS))


def test_the_decision_paper_is_short_and_says_that_nothing_was_changed():
    paper = text_of(DECISION)
    # One page in A4 with its two tables, in a type of 10.5 pt.
    assert len(paper.split()) <= 600
    for each in (
        "Nothing has been changed",
        "Recommendation (you decide)",
        "cannot be proved with the same test seeds",
        "behaviour the project invented",
    ):
        assert each in plain(paper)
