"""The figures in the texts about the evaluation: results/README.md, results/decision.md, and the
parts of README.md and of the design that tell of it. Each figure must be that of the stored
results. Results are only read here, and nothing is simulated.

1. Tables with results must be those that are made here (TABLES in the messages).
2. Every other figure needs a source with its unit: a piece such as "30 runs", or a mean with what
   it counts and its system, such as "84.6 copied packs" of D. The words around it are free.
3. The few sentences in VERDICTS stand word for word, because a wrong one needs no wrong figure.
   Whether they are true is worked out from the results.

After another wording: change VERDICTS. After a new figure: add it to pieces() or means(). After a
new title of a compared part: change PARTS. Not noticed: a wrong sentence without a figure that is
in no verdict, a right figure in a wrong sentence about the same thing, and "one" and "two".
"""

import json
import re
import tomllib
from typing import NamedTuple

import measure_tables as times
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

# How each compared part begins. A title: up to the next one of its level. An item of a list: up to
# the next item. Anything else: up to the next empty line. None: the whole file.
PARTS = {
    RESULTS: None,
    DECISION: None,
    README: [
        "| **Not known** |",
        "**The simulated behaviour is invented.**",
        "What the stored model is",
        "Do not train because of a result",
        "### The evaluation\n",
        "### What the evaluation shows",
        "- **How well it works with real packs",
        "- **The model learned from simulated",
    ],
    DESIGN: [
        "- **Training**",
        "- **Limit:**",
        "### Clone detection experiment",
        "### Performance",
        "**Changes made in Phase 7",
        "1. A fifth system was added",
        "**Open decision after Phase 7.**",
        "- The spread between the",
    ],
}

VERDICTS = {
    RESULTS: [
        "They are not the accuracy of MediShield in the real world, and no detection is complete",
        "The scratch code and the use of it found more copies, and they cost many false alarms",
        "By F1, B is better than D",
        "The rule on the sale (R2) gave almost only false alarms",
        "fewer than half of the warned packs were copied",
        "It makes F1 worse, both in E against D and in C against B",
        "If few buyers check, D is clearly better",
        "Some things were chosen after the results were known",
        "The test seeds are used up",
    ],
    DECISION: [
        "Nothing has been changed",
        "F1 weighs a missed copy like a false alarm",
        "Fewest false alarms: no alert from the score, present values",
        "Most copies found: score as today, chosen values",
        "as good an F1",
        "Highest F1: no alert from the score, chosen values",
        "these test seeds cannot prove a change that was made because of them",
        "Without the score, the chosen values gain little",
    ],
    README: [
        "They are not the accuracy of MediShield in the real world",
        "more than half of the warned packs were honest",
        "The anomaly score lowered F1, in E against D and in C against B",
    ],
    DESIGN: ["The score lowers F1."],
}

FIGURE = re.compile(
    r"\d+(?:[.,]\d+)*|\b(?:three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|"
    r"forty|fifty|sixty|hundred|thousand|half|halves|thirds?|quarters?|twice|double)\b",
    re.I,
)
# Names with a number in them are no figures.
NAMES = re.compile(
    r"`[^`]*`|\]\([^)]*\)|\bR[1-7]\b|\bF1(?: to F10)?\b|\bN1 to N6\b|\bS1 to S7\b|\bPhase [1-8]\b"
    r"|\bsections?\s+\d+(?: to \d+)?|\b95 % interval\b|\b95th percentile\b|\bA4\b|\bgoal 3\b"
    r"|\bSHA-256\b|\bscikit-learn 1\.10\.0\b|\b3\.12(?:\.3)?\b"
)


# --- The stored results ---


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


TODAY = ("present", "E")


def change(detection, first, second, name) -> measures.Interval:
    """The mean difference of two (values, system), run by run."""
    return measures.difference(
        *(
            detection.test["results"][kind][system]["all"]["each_run"][name]
            for kind, system in (first, second)
        )
    )


# --- 1. The tables ---


def table(head, rows):
    return "\n".join(f"| {' | '.join(row)} |" for row in [head, ["---"] * len(head), *rows])


def main_table(d, first, second, **titles):
    names = ("tp", "fp", "precision", "recall", "f1")
    return table(
        ["System", first, second, "Precision", "Recall", "F1"],
        [
            [titles.get(each, d.title(each)), *(d.figure(each, name).text() for name in names)]
            for each in tables.SYSTEMS
        ],
    )


def value_of(d):
    """A function that gives a value of a system as text, or a dash if it does not have it."""
    kinds = {
        "present": {each: tables.plain(d.test["values"]["present"][each]) for each in "BCDE"},
        "chosen": {each: d.chosen_values(each) for each in "BCDE"},
    }

    def value(kind, system, name):
        return f"{kinds[kind][system][name]:g}" if name in kinds[kind][system] else "–"

    return value


HEADS = {
    "differences": ["Mean difference, with its 95 % interval", "In F1", "Extra copied packs found",
                    "Extra honest packs warned about"],
    "times": ["Request", "At the same time", "Median", "95th percentile", "Complete in a second"],
    "decision": ["Anomaly score", "Rule values", "Copied packs found", "False alarms", "F1",
                 "Against today"],
}  # fmt: skip


def tables_of_results(d, speed):
    differences = [
        [
            f"{each['first']} minus {each['second']}",
            tables.with_interval(each["figures"]["f1"], 3),
            *(tables.signed(each["figures"][name]["mean"], 1) for name in ("tp", "fp")),
        ]
        for each in d.test["differences"]["present"]
    ]
    sentences = {
        "copied_packs": "{} of the packs are copied",
        "buyers_who_check": "{} of the buyers check",
        "LABEL_ONLY": "{} of the attacks are without a known code",
    }
    rows = [["As above", *(d.figure(each, "f1").text() for each in "BCDE")]]
    for name, sentence in sentences.items():
        for case in d.cases(name):
            if not case.get("is_present"):
                f1 = [d.varied(name, case, each, "f1").text() for each in "BCDE"]
                rows.append([sentence.format(tables.percent(case["value"])), *f1])
    value = value_of(d)
    values = [
        [d.title(each), kind.capitalize(), *(value(kind, each, name) for name in tables.VALUES)]
        + [d.figure(each, name, kind).text() for name in ("tp", "fp", "f1")]
        for each in "BCDE"
        for kind in ("present", "chosen")
    ]
    answers = []
    for title, name, pack, numbers in (
        ("Sale of a pack", "sale", None, (1, 8, 16)),
        ("Use of a scratch code", "use", None, (1, 16)),
        ("Check of a label, unused pack", "check", "unused", (1, 8, 32)),
    ):
        for at_once in numbers:
            one = level(speed, name, at_once, pack=pack)
            shown = [f"{times.shown(each)} ms" for each in (one.median, one.p95)]
            answers.append([title, str(at_once), *shown, times.rate(one.per_second)])
    return [
        main_table(d, "Copied packs found (TP)", "Honest packs warned about (FP)"),
        table(HEADS["differences"], differences),
        table(["Assumption", *"BCDE"], rows),
        table(["System", "Values", *tables.VALUES.values(), "TP", "FP", "F1"], values),
        table(HEADS["times"], answers),
    ]


def tables_of_decision(d):
    rows = []
    for score, kind, system in (
        ("as today", "present", "E"),
        ("gives no alert", "present", "D"),
        ("as today", "chosen", "E"),
        ("gives no alert", "chosen", "D"),
    ):
        copies, alarms = (
            tables.signed(change(d, (kind, system), TODAY, name).mean, 1) for name in ("tp", "fp")
        )
        against = "–" if (kind, system) == TODAY else f"{copies} copies, {alarms} alarms"
        figures = [d.figure(system, name, kind).text() for name in ("tp", "fp", "f1")]
        rows.append([score, kind, *figures, against])
    value = value_of(d)
    names = {
        "wrong_codes": f"R3: wrong codes in {rules.WRONG_CODE_HOURS} hours",
        "devices": "R4: devices",
        "scans": f"R5: scans in {rules.SCAN_MINUTES} minutes",
        "score_percentile": "Score limit (percentile)",
    }
    more, less = ("chosen", "E"), ("chosen", "D")
    kinds = {"present": TODAY, "chosen, with score": more, "chosen, without": less}
    return [
        table(HEADS["decision"], rows),
        table(
            ["Rule values", *names.values()],
            [[title, *(value(*each, name) for name in names)] for title, each in kinds.items()],
        ),
    ]


def made_tables(d, speed):
    heads = ("Copied packs found", "Honest packs warned about")
    title = f"{d.title('E')}, the application as it is"
    return {
        RESULTS: tables_of_results(d, speed),
        DECISION: tables_of_decision(d),
        README: [main_table(d, *heads, E=title)],
        DESIGN: [main_table(d, *heads)],
    }


# --- 2. The other figures ---


class Mean(NamedTuple):
    figure: str
    # A pattern for what it counts. It stands between this figure and the one before or after it.
    counts: str
    # The nearest one named in the sentence must be this. "": no one system's.
    system: str = ""
    # A pattern for something that the sentence must say too.
    also: str = ""


COPIES, HONEST = r"cop(?:ies|ied)", r"honest|false alarms?"


def means_of_times(speed):
    """Milliseconds, each with what was asked."""
    [pack] = {each["pack"] for each in speed["levels"] if each["part"] == "alone"}
    asked = {
        "sale": [level(speed, "sale", each) for each in (1, 16)],
        "check": [level(speed, "check", each, pack="unused") for each in (1, 32)],
        "median": [level(speed, "alone", pack=pack)],
    }
    return [Mean(times.shown(each.median), what) for what, found in asked.items() for each in found]


def means(d):
    def f(system, name, **more):
        return d.figure(system, name, **more).text()

    middle = {"severity": "medium_or_above"}
    first = f"{measures.FIRST_PACKS[0]}.copied"
    return [
        *(Mean(f(each, "tp"), COPIES, each) for each in "BCDE"),
        *(Mean(f(each, "fp"), HONEST, each) for each in "BCDE"),
        Mean(f("E", "fn"), COPIES, "E", r"\bnot?\b|missed|none"),
        Mean(f("D", "tp", **middle), COPIES, also="Medium|They then"),
        Mean(f("D", "fp", **middle), HONEST, also="Medium|They then"),
        Mean(f("D", "f1", **middle), "F1", also="Medium|They then"),
        *(Mean(f(each, "f1"), "F1|against|below", each) for each in "BCDE"),
        Mean(f("E", "f1", kind="chosen"), "", "E", "against"),
        Mean(f("E", "precision"), "precision"),
        Mean(f("E", "false_alarm_rate_if_checked"), "share", also=HONEST),
        Mean(f("E", "recall_by_attack.LABEL_ONLY"), "label alone", "E"),
        Mean(f("E", "recall_by_attack.CODE_COPIED_AFTER_USE"), "after its use", "E"),
        Mean(f("E", "recall_by_attack.COPY_CHECKED_FIRST"), "checked first", "E"),
        *(Mean(f(each, "checks_of_copies"), "checks of copies", each) for each in "BE"),
        *(Mean(f(each, "followed"), "packs|in a run", each) for each in "BE"),
        Mean(f("D", "packs_by_rule.R2.copied"), COPIES, "D", "rule"),
        Mean(f("D", "packs_by_rule.R2.honest"), HONEST, "D", "rule"),
        Mean(f("D", "only_this_rule.R2.copied"), "no other rule", "D"),
        Mean(d.packs("copied").text(), COPIES),
        Mean(d.packs("honest").text(), "honest"),
        Mean(d.packs("copied_with_a_checked_copy").text(), COPIES, also="checked"),
        Mean(d.packs("honest_and_checked").text(), "honest", also="checked"),
        Mean(f("E", f"first_in_list.{first}"), "when the score|with the score"),
        Mean(f("E", f"first_in_list_without_score.{first}"), "was not|without|its first"),
    ]


def pieces(d, speed):
    """Figures that have the same meaning wherever they stand, each with its unit."""
    assumed, share = simulate.load(), tables.percent
    model = json.loads((ROOT / "backend/app/detection/model.json").read_text())
    trained = model["training"]["seeds"]
    kept = {name: list(simulate.seeds(name)) for name in ("tuning", "test")}
    runs, packs = d.runs, d.test["packs_per_run"]
    unused = kept["test"][runs : 2 * runs]
    seeds = [trained, kept["tuning"], kept["test"], d.tuning["seeds"], d.test["seeds"], unused]

    def both(first, second):
        return [change(d, first, second, name).mean for name in ("tp", "fp")]

    today, first = both(("chosen", "E"), TODAY), both(("chosen", "E"), ("present", "D"))
    values = [tables.signed(each, 1) for each in both(("chosen", "D"), ("present", "D"))]
    f1 = [each["figures"]["f1"] for each in d.test["differences"]["present"]]
    e = {name: d.figure("E", name).text() for name in ("tp", "fp", "fn", "by_luck")}
    copied, honest = (d.packs(each).text() for each in ("copied", "honest"))
    rows = f"{model['training']['rows']:,}"
    assert len(d.tuning["systems"]["D"]["present"]["values"]) == 3
    return [
        *(f"{each[0]} to {each[-1]}" for each in seeds),
        f"{runs} runs", f"{runs} seeds", f"{packs} packs",
        f"{rows} packs", f"{rows} simulated packs",
        f"chance of {share(assumed.copied_packs)}", f"{share(assumed.buyers_who_check)} check",
        f"{share(assumed.attacks['LABEL_ONLY'])} of the attacks",
        f"after the code was used ({share(assumed.attacks['CODE_COPIED_AFTER_USE'])})",
        f"a copy is checked first ({share(assumed.attacks['COPY_CHECKED_FIRST'])})",
        f"{share(assumed.sale_not_recorded)} of honest packs without a recorded sale",
        f"{len(d.tuning['systems']['D']['combinations'])} combinations", "three limits",
        f"{evaluate.SALE_AGE_DAYS} days after the sale", "10 % of the buyers check",
        f"{assumed.late_first_check_within_days} + {assumed.check_again_within_days} days",
        f"random state {model['training']['random_state']}", f"{model['limit']:.3f}",
        f"{train.LIMIT_PERCENTILE}th percentile", f"first {measures.FIRST_PACKS[0]} packs",
        f"first {tables.listed([str(each) for each in measures.FIRST_PACKS])} packs",
        *(f"{tables.signed(each['mean'], 3)} for {pair}"
          for each, pair in zip(f1, ("E minus D", "C minus B"), strict=True)),
        *(tables.interval(each, 3) for each in f1),
        f"{e['by_luck']} of the {e['tp']} copied packs",
        f"{e['fp']} of {honest} honest packs", f"{e['fn']} of {copied} copied packs",
        # The differences in decision.md.
        f"{today[0]:.1f} more copies", f"{-today[1]:.1f} fewer false alarms",
        f"{first[0]:.1f} more copies", f"{first[1]:.1f} more false alarms",
        f"{values[0]} copies", f"{values[1]} false alarms",
        f"{-both(('present', 'D'), TODAY)[0]:.1f} copies",
        *pieces_of_times(speed), *COUNTED,
    ]  # fmt: skip


def pieces_of_times(speed):
    block, computer, missed = speed["block"], speed["computer"], speed["not_judged"]
    checks = speed["planned"]["rows"]["scan_records"]
    rate = [
        level(speed, "check", each, pack=pack).per_second
        for each in (4, 8, 16, 32)
        for pack in ("unused", "used")
    ]
    judged = [times.shown(level(speed, "judge", size=each).median) for each in (1, 500)]
    return [
        f"{times.shown(level(speed, 'check', 32, pack='unused').median)} ms with 32",
        *("32 checks at the same time", "less than 0.1 s for a single check"),
        f"{judged[0]} ms with one check and {judged[1]} ms with 500",
        *(f"{block['seconds']:g} s", f"{block['transactions']} writes"),
        *(f"{each} at the same time" for each in (4, 8, 16)),
        "16 sales at the same time",
        f"between {min(rate):.0f} and {max(rate):.0f} were complete",
        *(f"{speed['minutes']} minutes", f"{computer['processors']} processors"),
        f"{computer['memory_gib']} GiB",
        *(f"{missed} of {checks} checks", f"{missed} of the {checks} checks"),
    ]


# What no result decides: counts of things in the text, rules of the method, dates.
COUNTED = [
    "three questions", "three kinds of attack", "five systems", "three separate groups",
    "result of 0", "2 TP", "above 0", "at most four devices", "all four together",
    "less than 0.02", "four organisations", "5 checks a second", "first three compare",
    "four charts", "1 % of the checks", "1 % of checks", "30 December 2026", "2026-12-30",
    "100 trees", "256 samples", "fewer than half of the warned packs",
    "more than half of the warned packs",
]  # fmt: skip


def plain(text):
    # A table may have the line below its head with or without spaces.
    text = re.sub(r"\|(?: ?-{3,} ?\|)+", "|---|", text)
    return " ".join(re.sub(r"\*\*|```\w*", "", text).split())


def part(document, text, start):
    """From where it begins to its end, see PARTS."""
    if start == text:
        return text
    if text.count(start) != 1:
        pytest.fail(
            f'{document}: "{start.strip()}", with which a compared part begins, is there '
            f"{text.count(start)} times and not once. If it has a new title or wording, write "
            "that into PARTS in ml/tests/test_documents.py.",
            pytrace=False,
        )
    first = text.index(start)
    if start.startswith("#"):
        depth = len(start) - len(start.lstrip("#"))
        end = rf"^#{{2,{depth}}} "
    else:
        end = r"\n- |\n\n" if start.startswith("- ") else r"\n\n"
    rest = first + len(start.rstrip())
    after = re.search(end, text[rest:], re.M)
    return text[first : rest + after.start() if after else len(text)]


def compared(document, text):
    if PARTS[document] is None:
        return text
    return "\n\n".join(part(document, text, start) for start in PARTS[document])


def without_tables(text, expected):
    """What is left of the text, and the expected tables that are not in it."""
    text = plain(re.sub(r"^(#+ |)\d+\. ", r"\1", text, flags=re.M))
    missing = [each for each in expected if plain(each) not in text]
    for each in expected:
        text = text.replace(plain(each), ". ")
    return text, missing


def fits(mean, sentence, place, before, after):
    if not re.search(mean.counts, before) and not re.search(mean.counts, after):
        return False
    if not re.search(mean.also, sentence):
        return False
    systems = [(each.start(), each[0]) for each in re.finditer(r"\b[B-E]\b", sentence)]
    if not mean.system or not systems:
        return True
    earlier = [name for start, name in systems if start < place]
    return mean.system == (earlier[-1] if earlier else systems[0][1])


def without_source(text, some_pieces, some_means):
    """Every figure without a source, with the words around it."""
    patterns = [
        re.compile(rf"(?<![\w.,−+]){re.escape(each)}(?!\w|[.,]\d)", re.I) for each in some_pieces
    ]
    found = []
    for sentence in re.split(r"(?<=[.:;)|]) +(?=[-A-Z])", text):
        names = [each.span() for each in NAMES.finditer(sentence)]
        covered = [each.span() for every in patterns for each in every.finditer(sentence)]
        figures = [
            each
            for each in FIGURE.finditer(sentence)
            if not any(start <= each.start() and each.end() <= end for start, end in names)
        ]
        ends = [0, *(each.end() for each in figures)]
        starts = [*(each.start() for each in figures), len(sentence)]
        for number, each in enumerate(figures):
            if any(start <= each.start() and each.end() <= end for start, end in covered):
                continue
            before = sentence[ends[number] : each.start()]
            after = sentence[each.end() : starts[number + 1]]
            if not any(
                mean.figure == each[0] and fits(mean, sentence, each.start(), before, after)
                for mean in some_means
            ):
                around = sentence[max(0, each.start() - 60) : each.end() + 40]
                found.append(f"no source for {each[0]}: ...{around}...")
    return found


def text_of(document):
    return (ROOT / document).read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def check(detection, speed):
    """What is wrong with the figures of a text. Empty if nothing is."""
    expected = made_tables(detection, speed)
    sources = pieces(detection, speed), means(detection) + means_of_times(speed)

    def faults(document, text):
        rest, missing = without_tables(compared(document, text), expected[document])
        return [f"TABLES, not in the text:\n{each}" for each in missing] + without_source(
            rest, *sources
        )

    return faults


@pytest.mark.parametrize("document", PARTS)
def test_every_figure_has_its_source(document, check):
    assert check(document, text_of(document)) == []


@pytest.mark.parametrize("document", PARTS)
def test_any_single_figure_that_is_changed_is_noticed(document, check):
    """Every one, each time with all others as they are."""
    text = text_of(document)
    parts = [part(document, text, start) for start in PARTS[document] or [text]]
    changed = 0
    for each in parts:
        free = [match.span() for match in NAMES.finditer(each)]
        free += [match.span() for match in re.finditer(r"^(?:#+ )?\d+\. ", each, re.M)]
        for match in FIGURE.finditer(each):
            if any(start < match.end() and match.start() < end for start, end in free):
                continue
            last = match[0][-1]
            # Another last digit, or another number word.
            other = f"{match[0][:-1]}{(int(last) + 1) % 10}" if last.isdigit() else "nine"
            wrong = each[: match.start()] + other + each[match.end() :]
            assert check(document, text.replace(each, wrong)), (match[0], match.start())
            changed += 1
    assert changed >= 10


WRONG = [
    "The recall was 0.865.",
    "E found 84.6 copied packs.",
    "D found 79.9 copied packs and warned about 84.6 honest packs.",
    "E found 13.4 copied packs.",
    "It finds 99 % of all copies.",
    "E finds 86 percent of all copies.",
    "Two thirds of these were never checked.",
    "Nine systems were compared.",
    "A check takes 44 ms.",
    "A sale takes 400 ms.",
]
HARMLESS = [
    "We asked three questions.",
    "E missed 13.4 copied packs.",
    "D warned about 79.9 honest packs, and it found 84.6 copied packs.",
    "All of it comes from 30 runs with 2000 packs.",
    "The computer has 4 processors.",
]


@pytest.mark.parametrize("document", PARTS)
def test_a_wrong_sentence_is_noticed_and_other_words_are_not(document, check):
    text = text_of(document)
    each = part(document, text, (PARTS[document] or [text])[0]).rstrip()
    for sentence in WRONG:
        assert check(document, text.replace(each, f"{each} {sentence}")), sentence
    for sentence in HARMLESS:
        assert check(document, text.replace(each, f"{each} {sentence}")) == [], sentence


def test_a_part_that_is_missing_is_named():
    with pytest.raises(pytest.fail.Exception, match="The evaluation.*PARTS"):
        compared(README, text_of(README).replace("### The evaluation\n", "### Another title\n"))


def results_in(text):
    """Lines outside the compared parts with what reads like a figure of the evaluation."""
    about = r"\bcop(?:ies|ied)\b|honest packs|false alarm|precision|recall\b|\bF1 (?:of|was)|A sale"
    number = r"(?<![\d.])(?:[01]\.\d{3}|\d+\.\d+|\d+ ?(?:%|percent|ms))(?!\d|\.\d)"
    return [
        line for line in text.splitlines() if re.search(about, line) and re.search(number, line)
    ]


@pytest.mark.parametrize("document", [README, DESIGN])
def test_no_result_stands_outside_the_parts_that_are_compared(document):
    text = text_of(document)
    for start in PARTS[document]:
        text = text.replace(part(document, text, start), "\n")
    assert results_in(text) == []
    for new in WRONG[:1] + WRONG[4:6] + WRONG[-1:] + ["E found 85.6 copied packs."]:
        assert results_in(f"{text}\n{new}\n"), new


# --- 3. The verdicts ---


@pytest.mark.parametrize("document", VERDICTS)
def test_the_verdicts_stand_word_for_word(document):
    said = plain(text_of(document))
    missing = [each for each in VERDICTS[document] if each not in said]
    assert missing == [], "Is the new wording still true? Then write it into VERDICTS."


def test_what_the_texts_say_in_words_is_so(detection, speed):
    """Not here, because "evaluate tables" stops if it is not so: B is better than D, the score
    lowers F1, few buyers, the age of the sale, and "only narrowly" (Fits in tables.py)."""
    d = detection

    def mean(system, name, kind="present", severity="all"):
        return d.figure(system, name, kind, severity).mean

    # "Fewer than half of the warned packs were copied", "more than half were honest".
    assert mean("E", "precision") < 0.5
    # "The chosen values gave a higher F1 for every system", and "at least one at an edge".
    tried = tomllib.loads((ROOT / "ml/evaluation.toml").read_text())["values"]
    for system in "BCDE":
        assert change(d, ("chosen", system), ("present", system), "f1").low > 0
        assert any(
            value in (min(tried[name]["tried"]), max(tried[name]["tried"]))
            for name, value in d.chosen_values(system).items()
        )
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


def test_the_code_and_the_use_found_the_extra_copies_and_the_sale_hardly_any(detection):
    def mean(name):
        return detection.figure("D", name).mean

    # Without R2, D would find all but these. The rest of what D has and B has not are R1, R3, R6.
    extra = mean("tp") - detection.figure("B", "tp").mean
    assert mean("only_this_rule.R2.copied") < 0.02 * extra
    # "Almost only false alarms".
    assert mean("packs_by_rule.R2.honest") > 30 * mean("packs_by_rule.R2.copied")
    # "A copy never sets off R2": no pack with a copied code, and for the others hardly after a
    # copy was checked, which the genuine buyer can cause too.
    for attack in ("CODE_COPIED_AFTER_USE", "COPY_CHECKED_FIRST"):
        assert mean(f"packs_by_rule.R2.{attack}") == 0


def test_the_options_of_the_decision_are_what_they_are_called(detection):
    options = [(kind, system) for kind in ("present", "chosen") for system in "DE"]

    def mean(option, name):
        return detection.figure(option[1], name, option[0]).mean

    assert min(options, key=lambda each: mean(each, "fp")) == ("present", "D")
    assert max(options, key=lambda each: mean(each, "tp")) == ("chosen", "E")
    assert max(options, key=lambda each: mean(each, "f1")) == ("chosen", "D")
    # "As good an F1".
    near = change(detection, ("chosen", "E"), ("present", "D"), "f1")
    assert near.low < 0 < near.high and abs(near.mean) < 0.005
    # "Gain little".
    assert 0 < change(detection, ("chosen", "D"), ("present", "D"), "f1").mean < 0.02


def test_the_decision_paper_is_short():
    # One page in A4 with margins of 25 mm, in a type of 11 pt and tables of 10 pt.
    assert len(text_of(DECISION).split()) <= 610


# --- The commits ---

# Compared by their titles in both repositories.
COMMITS = {
    "0f9bfcc": "a7c4313",
    "79e275e": "9e79875",
    "5957c44": "5b9d86d",
    "ed4a82a": "bfc7663",
    "686ac45": "455cb8a",
}


def test_the_commits_have_their_names_in_the_public_repository(speed):
    text = text_of(RESULTS)
    pairs = dict(re.findall(r"^\| [^|]+ \| `([0-9a-f]{7})` \| `([0-9a-f]{7})` \|$", text, re.M))
    added = {name: other for name, other in pairs.items() if name not in COMMITS}
    assert pairs == COMMITS | added
    assert speed["commit"][:7] in COMMITS
    # Only the pair of the last run of all tests may be added, and it must be of the stored run.
    stored = json.loads((ROOT / "results/tests/evidence.json").read_text())["commit"]
    assert list(added) in ([], [stored[:7]])
    assert set(re.findall(r"`([0-9a-f]{7})`", text)) == {*pairs, *pairs.values()}
