"""The replay: does it see what the application sees at each check, and nothing else? Only training
seeds are used, and nothing here says how many copied packs a system finds.
"""

import json
import re
from dataclasses import replace
from datetime import datetime, timedelta
from itertools import pairwise, product

import pytest

import measures
import replay
import simulate
import train
import vectors
from app.detection import features, forest, rules
from app.detection.checks import Check, Pack
from replay import SCORE, SEVERITY

SETTINGS = replay.load()
MODEL, SCAN_ONLY = replay.load_model(sees_codes=True), replay.load_model(sees_codes=False)
ASSUMED = simulate.load()
PRESENT, PRESENT_SCAN_ONLY = (
    measures.Values(rules.WRONG_CODES, rules.DEVICES, rules.SCANS, model.limit)
    for model in (MODEL, SCAN_ONLY)
)
D, E = SETTINGS.systems["D"], SETTINGS.systems["E"]
START = simulate.START
MINUTE, HOUR = timedelta(minutes=1), timedelta(hours=1)

FEW = simulate.run(replace(ASSUMED, packs=200), 1000)
# Many copies and many checks, so that every rule applies often, also with the highest limits.
BUSY = simulate.run(
    replace(ASSUMED, packs=60, copied_packs=0.7, buyers_who_check=0.8, another_scan=0.6), 1001
)


def cut(simulated: simulate.Simulated, number: int) -> simulate.Simulated:
    """The pack as if nobody had checked it after check `number`. What the ledger was told later is
    still in it, so that a system could look at it by mistake."""
    pack = simulated.pack
    return replace(simulated, pack=replace(pack, checks=pack.checks[:number]))


# --- The same as the application ---


def scores(pack: Pack, model: replay.Model = MODEL) -> list[float]:
    return [model.forest.score(features.of(pack, check.at)) for check in pack.checks]


def stored(
    pack: Pack, limits: list[float], scored: list[float], severities=("HIGH", "MEDIUM", "LOW")
) -> list[dict]:
    """The open alerts at the end, for each limit of the score, as judge_pack() and raise_alerts()
    keep them. Written out again here, with the application's own judge(). `severities`: only these
    alerts are kept."""
    kept = [{} for _ in limits]
    for check, score in zip(pack.checks, scored, strict=True):
        found = [(f.rule, f.severity, f.evidence) for f in rules.judge(pack, check.at)]
        for limit, alerts in zip(limits, kept, strict=True):
            unusual = [(SCORE, "LOW", {})] if score > limit else []
            for rule, severity, evidence in found + unusual:
                if severity not in severities:
                    continue
                alert = alerts.setdefault(rule, {"severity": severity, "changes": []})
                if alert.get("evidence") != evidence:
                    alert["evidence"] = evidence
                    alert["changes"].append(check.at)
            for alert in alerts.values():
                alert["score"] = score
    return kept


def same(warning: measures.Warning | None, alerts: dict) -> None:
    assert (warning is not None) == bool(alerts)
    if warning is None:
        return
    assert set(warning.rules) == set(alerts)
    for rule, raised in warning.rules.items():
        assert list(raised.changes) == alerts[rule]["changes"]
        assert SEVERITY[rule] == alerts[rule]["severity"]
        if rule != SCORE:
            assert raised.value in alerts[rule]["evidence"].values()
        assert warning.score == alerts[rule]["score"]
    assert warning.at == min(alert["changes"][0] for alert in alerts.values())
    assert warning.last_change == max(alert["changes"][-1] for alert in alerts.values())
    ranks = ["HIGH", "MEDIUM", "LOW"]
    assert warning.severity == min((a["severity"] for a in alerts.values()), key=ranks.index)


def test_with_the_present_values_the_warnings_are_those_of_the_application():
    seen = set()
    for each in FEW:
        reached = replay.peaks(each, MODEL)
        for number in range(1, len(each.pack.checks) + 1):
            part = cut(each, number).pack
            (alerts,) = stored(part, [MODEL.limit.score], scores(part))
            same(measures.warned(replay.peaks(cut(each, number), MODEL), E, PRESENT), alerts)
            seen |= set(alerts)
        (alerts,) = stored(each.pack, [MODEL.limit.score], scores(each.pack))
        same(measures.warned(reached, E, PRESENT), alerts)
    assert len(seen) >= 4


def test_every_combination_of_values_gives_what_judging_with_it_would(monkeypatch):
    tried = {name: value.tried for name, value in SETTINGS.values.items()}
    percentiles = train.limits(MODEL, tried["score_percentile"])
    limits = [limit.score for limit in percentiles.values()]
    reached = [replay.peaks(each, MODEL) for each in BUSY]
    scored = [scores(each.pack) for each in BUSY]
    seen = set()
    for wrong, devices, scans in product(tried["wrong_codes"], tried["devices"], tried["scans"]):
        # Only here, to ask the application's own code. replay.py never changes them.
        monkeypatch.setattr(rules, "WRONG_CODES", wrong)
        monkeypatch.setattr(rules, "DEVICES", devices)
        monkeypatch.setattr(rules, "SCANS", scans)
        for each, peaks, known in zip(BUSY, reached, scored, strict=True):
            for limit, alerts in zip(
                percentiles.values(), stored(each.pack, limits, known), strict=True
            ):
                same(
                    measures.warned(peaks, E, measures.Values(wrong, devices, scans, limit)), alerts
                )
                seen |= set(alerts)
    assert seen == set(SEVERITY)


@pytest.mark.parametrize("system", "BCDE")
@pytest.mark.parametrize("least", ["LOW", "MEDIUM", "HIGH"])
def test_every_system_and_severity_gives_what_the_application_would(system, least):
    """A system without codes is the application on a pack that never had any. One without a score
    is the application with a limit that no score is above."""
    compared = SETTINGS.systems[system]
    model, values = (MODEL, PRESENT) if compared.sees_codes else (SCAN_ONLY, PRESENT_SCAN_ONLY)
    limit = model.limit.score if SCORE in compared.rules else 1.0
    severities = {"LOW": ("HIGH", "MEDIUM", "LOW"), "MEDIUM": ("HIGH", "MEDIUM"), "HIGH": ("HIGH",)}
    seen = set()
    for each in FEW + BUSY:
        pack = each.pack
        if not compared.sees_codes:
            scans = [check for check in pack.checks if check.stage == "SCAN"]
            pack = Pack(scans, pack.sale_at, None, None)
        (alerts,) = stored(pack, [limit], scores(pack, model), severities[least])
        if SCORE not in compared.rules:
            for alert in alerts.values():
                alert["score"] = None
        same(measures.warned(replay.peaks(each, model), compared, values, least), alerts)
        seen |= set(alerts)
    # Each rule that can warn did so, so the comparison is not empty.
    assert seen == {rule for rule in compared.rules if SEVERITY[rule] in severities[least]}


@pytest.mark.parametrize("rule", ["R3", "R5"])
@pytest.mark.parametrize("late", [timedelta(0), timedelta(microseconds=1)])
def test_a_time_window_ends_where_that_of_the_application_does(rule, late):
    window, count, kind = {
        "R3": (rules.WRONG_CODE_HOURS * HOUR, rules.WRONG_CODES, ("REDEEM", "WRONG", "WRONG_CODE")),
        "R5": (rules.SCAN_MINUTES * MINUTE, rules.SCANS, ("SCAN", "NONE", "READY")),
    }[rule]
    times = [START] * (count - 1) + [START + window + late]
    pack = Pack([Check(at, "buyer", *kind) for at in times], START, None, None)
    applies = rule in {finding.rule for finding in rules.judge(pack, times[-1])}
    assert applies == (late == timedelta(0))
    assert (replay.reached(pack)[rule] >= count) == applies


def test_a_rule_can_fall_and_rise_again_without_new_evidence():
    # Three wrong codes, a day without any, and three again: the evidence is the same, so the
    # application changes nothing. A fourth is new.
    def wrong(*hours: float) -> simulate.Simulated:
        checks = [
            Check(START + hour * HOUR, "buyer", "REDEEM", "WRONG", "WRONG_CODE") for hour in hours
        ]
        return simulate.Simulated(Pack(checks, START, None, None), False, None)

    again = [0, 1, 2, 100, 101, 102]
    for hours, changes in ((again, [2]), ([*again, 103], [2, 103])):
        warning = measures.warned(replay.peaks(wrong(*hours), MODEL), D, PRESENT)
        assert list(warning.rules["R3"].changes) == [START + hour * HOUR for hour in changes]


# --- Nothing from after the moment of judging ---


@pytest.mark.parametrize("sees_codes", [True, False])
def test_what_was_reached_at_a_check_does_not_depend_on_later_ones(sees_codes):
    model = MODEL if sees_codes else SCAN_ONLY
    for each in FEW + BUSY[:20]:
        full = replay.peaks(each, model)
        for number, last in enumerate(each.pack.checks, 1):
            until = replay.peaks(cut(each, number), model)
            assert until.changes == {
                rule: tuple(change for change in changes if change[0] <= last.at)
                for rule, changes in full.changes.items()
            }


def test_a_sale_and_a_use_are_not_known_before_they_happened():
    checks = [Check(START + hour * HOUR, "buyer", "SCAN", "NONE", "READY") for hour in range(4)]
    pack = Pack(checks, START + 1 * HOUR, START + 2 * HOUR, "buyer")
    known = [(each.sale_at, each.used_at, each.used_by) for each in replay.moments(pack)]
    sale, use = START + HOUR, START + 2 * HOUR
    assert known == [
        (None, None, None),
        (sale, None, None),  # at that moment counts
        (sale, use, "buyer"),
        (sale, use, "buyer"),
    ]
    assert [len(each.checks) for each in replay.moments(pack)] == [1, 2, 3, 4]


def test_a_pack_that_is_used_later_is_judged_as_unused_before():
    scans = [
        Check(START + hour * HOUR, name, "SCAN", "NONE", "READY")
        for hour, name in enumerate(("somebody before the sale", "buyer", "family of buyer"))
    ]
    unused = simulate.Simulated(Pack(scans, START, None, None), False, None)
    used = replace(unused, pack=replace(unused.pack, used_at=START + 9 * HOUR, used_by="buyer"))
    assert replay.peaks(used, MODEL) == replay.peaks(unused, MODEL)
    earlier = replace(unused, pack=replace(unused.pack, used_at=START + HOUR, used_by="buyer"))
    assert replay.peaks(earlier, MODEL).highest["R6"] == 1


def test_more_checks_than_the_application_reads_are_refused():
    checks = [Check(START + n * HOUR, "buyer", "SCAN", "NONE", "READY") for n in range(501)]
    with pytest.raises(ValueError, match="500"):
        list(replay.moments(Pack(checks, START, None, None)))


# --- What a scan system must not learn ---


def test_packs_that_differ_only_in_codes_and_use_are_the_same_without_codes():
    changed = 0
    for each in FEW + BUSY:
        pack = each.pack
        # As if nobody had entered a code, and as if every code had been wrong.
        never = Pack([c for c in pack.checks if c.stage == "SCAN"], pack.sale_at, None, None)
        wrong = [
            c if c.stage == "SCAN" else replace(c, code_result="WRONG", result="WRONG_CODE")
            for c in pack.checks
        ]
        others = [never, Pack(wrong, pack.sale_at, None, None)]
        if pack.used_at:
            others.append(replace(pack, used_at=pack.used_at + 5 * HOUR, used_by="another"))
        for other in others:
            assert replay.without_codes(other) == replay.without_codes(pack)
            changed += other != pack
            assert replay.judged(replay.without_codes(other), SCAN_ONLY.forest) == (
                replay.peaks(each, SCAN_ONLY).changes
            )
    assert changed > 100


def test_without_codes_no_rule_that_needs_one_ever_counts_anything():
    for each in BUSY:
        highest = replay.peaks(each, SCAN_ONLY).highest
        assert not any(highest[rule] for rule in replay.CODE_RULES)
        assert highest["R4"] >= bool(each.pack.checks)


def test_the_names_of_the_devices_change_nothing():
    # They tell which check is one of a copy, and no system may learn that.
    for each in FEW + BUSY:
        numbers = {}
        for check in each.pack.checks:
            numbers.setdefault(check.device, f"device {len(numbers)}")
        renamed = replace(
            each.pack,
            checks=[replace(check, device=numbers[check.device]) for check in each.pack.checks],
            used_by=numbers.get(each.pack.used_by),
        )
        assert replay.judged(renamed, MODEL.forest) == replay.judged(each.pack, MODEL.forest)


# --- Model, limit and system belong together ---


def test_a_model_for_the_other_way_of_seeing_is_refused():
    # Otherwise system C could be given the scores of the application's model.
    for file, sees_codes in ((forest.MODEL, False), (replay.SCAN_ONLY_MODEL, True)):
        with pytest.raises(ValueError, match="other way"):
            replay.Model(forest.load(file), sees_codes)


def test_a_limit_of_the_other_model_is_refused():
    packs = {
        "C": (replay.peaks(FEW[0], SCAN_ONLY), PRESENT),
        "E": (replay.peaks(FEW[0], MODEL), PRESENT_SCAN_ONLY),
    }
    for name, (peaks, values) in packs.items():
        system = SETTINGS.systems[name]
        with pytest.raises(ValueError, match="another model"):
            measures.warned(peaks, system, values)
        with pytest.raises(ValueError, match="another model"):
            measures.tally([peaks], system, values)


# --- Which checks are those of a copy ---


def test_the_simulator_still_names_its_devices_as_the_figures_need_it():
    # If this fails, simulate.py names its devices in another way: change replay.copy_checks().
    assumed = replace(ASSUMED, copied_packs=0.9, buyers_who_check=0.9, scanned_before_sale=0.5)
    found = {
        re.sub(r"\d+", "1", check.device)
        for each in simulate.run(assumed, 1000)
        for check in each.pack.checks
    }
    genuine = {"somebody before the sale", "buyer", "buyer, new device", "family of buyer"}
    assert found == genuine | {"copy 1", "copy 1, new device", "family of copy 1"}


def test_the_checks_of_copies_are_found_by_name():
    names = ["buyer", "copy 2", "family of copy 2", "family of buyer", "copy 13, new device"]
    checks = [
        Check(START + n * HOUR, name, "SCAN", "NONE", "READY") for n, name in enumerate(names)
    ]
    found = replay.copy_checks(Pack(checks, START, None, None))
    assert found == (START + HOUR, START + 2 * HOUR, START + 4 * HOUR)
    for name in ("fake 1", "copy", "a buyer", "copy 1\n", ""):
        with pytest.raises(ValueError, match="unknown name"):
            replay.copy_checks(Pack([replace(checks[0], device=name)], START, None, None))


def test_only_a_copied_pack_has_checks_of_copies_and_all_are_counted_for_every_system():
    for each in FEW + BUSY:
        seen, unseen = replay.peaks(each, MODEL), replay.peaks(each, SCAN_ONLY)
        assert seen.copy_checks == unseen.copy_checks
        assert seen.checked == unseen.checked == bool(each.pack.checks)
        assert each.copied or not seen.copy_checks


# --- evaluation.toml ---


def test_the_systems_and_values_are_those_of_the_plan():
    scan, everything = ("R4", "R5"), ("R1", "R2", "R3", "R4", "R5", "R6")
    systems = {name: (each.rules, each.sees_codes) for name, each in SETTINGS.systems.items()}
    assert systems == {
        "A": ((), False),
        "B": (scan, False),
        "C": ((*scan, SCORE), False),
        "D": (everything, True),
        "E": ((*everything, SCORE), True),
    }
    assert SETTINGS.values == {
        "wrong_codes": replay.Tried(3, (2, 3, 4, 5)),
        "devices": replay.Tried(4, (2, 3, 4, 5, 6)),
        "scans": replay.Tried(6, (3, 4, 5, 6, 8)),
        "score_percentile": replay.Tried(99, (90, 95, 97, 99, 99.5)),
    }
    assert SETTINGS.variations == {
        "copied_packs": (0.01, 0.10),
        "buyers_who_check": (0.10, 0.60),
        "LABEL_ONLY": (0.20, 0.80),
    }
    assert (SETTINGS.seeds("tuning"), SETTINGS.seeds("test")) == (
        range(2000, 2030),
        range(3000, 3030),
    )


def test_the_present_values_are_those_of_the_application():
    present = {name: value.present for name, value in SETTINGS.values.items()}
    assert present == {
        "wrong_codes": rules.WRONG_CODES,
        "devices": rules.DEVICES,
        "scans": rules.SCANS,
        "score_percentile": train.LIMIT_PERCENTILE,
    }


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("[systems.E]", "[systems.F]"),
        ("[variations]", "[varied]"),
        ("tuning = 30", "tuning = 101"),
        ("tuning = 30", "tuned = 30"),
        ("[values.scans]", "[values.scan]"),
        ("copied_packs = [", "copied = ["),
        ("copied_packs = [0.01", "copied_packs = [1.01"),
        ("copied_packs = [0.01, 0.10]", "copied_packs = []"),
        ('title = "Scan rules"\n', ""),
        ('title = "Scan rules"\n', 'title = "Scan rules"\ncolour = "red"\n'),
        ('rules = ["R4", "R5"]', 'rules = ["R4", "R8"]'),
        ('rules = ["R4", "R5"]', 'rules = ["R4", "R4"]'),
        ('rules = ["R4", "R5"]', 'rules = ["R4", "R1"]'),  # needs a code
        ("sees_codes = true", 'sees_codes = "true"'),
        ("present = 3", "present = 9"),
        ("tried = [2, 3, 4, 5]", "tried = [0, 3, 4, 5]"),
        ("tried = [2, 3, 4, 5]", "tried = [3, 3, 4, 5]"),
        ("tried = [2, 3, 4, 5]", "tried = [2.5, 3, 4, 5]"),
        ("99, 99.5]", "99, 100]"),
        ("present = 3\n", ""),
    ],
)
def test_what_cannot_be_is_refused(tmp_path, old, new):
    text = replay.FILE.read_text()
    assert old in text
    file = tmp_path / "evaluation.toml"
    file.write_text(text.replace(old, new, 1))
    with pytest.raises((TypeError, ValueError)):
        replay.load(file)


# --- docs/replay-vectors.json, which the tests of the API judge too ---


def test_the_stored_vectors_are_what_the_code_gives_now(tmp_path):
    # If this fails, the simulator, the rules, the model or the replay was changed. To write them:
    # cd ml && PYTHONPATH=../backend uv run --locked python vectors.py
    vectors.write(tmp_path / "vectors.json")
    assert (tmp_path / "vectors.json").read_bytes() == vectors.FILE.read_bytes()


def test_the_vectors_hold_the_moments_that_matter():
    """Read from the file alone, and not as vectors.py finds them."""
    between = refused = early = falls = 0
    for pack in json.loads(vectors.FILE.read_text())["packs"]:
        checks = pack["checks"]
        times = [datetime.fromisoformat(check["at"]) for check in checks]
        if pack["sale_at"]:
            before = [at < datetime.fromisoformat(pack["sale_at"]) for at in times]
            between += any(before) and not all(before)
            refused += any(check["result"] == "NO_SALE" for check in checks) and not all(before)
        if pack["used_at"]:
            used = checks.index(next(each for each in checks if each["result"] == "PASSED"))
            early += any(each["device"] != pack["used_by"] for each in checks[:used])
        for one, following in pairwise(checks):
            for rule, alert in following["open"].items():
                old = one["open"].get(rule)
                if old and rule != SCORE and alert["value"] < old["value"]:
                    assert alert["times"] == old["times"] + 1
                    falls += 1
    assert between and refused and early and falls


def test_the_vectors_hold_every_attack_and_every_rule():
    file = json.loads(vectors.FILE.read_text())
    assert (file["seed"], file["model"], len(file["packs"])) == (
        1000,
        MODEL.forest.version,
        20,
    )
    assert {each["attack"] for each in file["packs"]} == {None, *ASSUMED.attacks}
    raised = {rule for pack in file["packs"] for check in pack["checks"] for rule in check["open"]}
    assert raised == set(SEVERITY)
    ends = [pack["checks"][-1]["open"] for pack in file["packs"] if pack["attack"] is None]
    assert any(ends) and not all(ends)
    for pack in file["packs"]:
        times = [datetime.fromisoformat(check["at"]) for check in pack["checks"]]
        assert times == sorted(times)
