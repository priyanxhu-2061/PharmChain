"""Writes docs/replay-vectors.json: simulated packs, and the alerts that replay.py and measures.py
expect to be open after each check. The tests of the API put the same checks into its database and
compare. So what Phase 7 measures is what really runs.

    cd ml && PYTHONPATH=../backend uv run --locked python vectors.py
"""

import json
from dataclasses import replace
from datetime import datetime
from itertools import pairwise
from pathlib import Path

import measures
import replay
import simulate
from app.detection import rules

FILE = Path(__file__).parents[1] / "docs" / "replay-vectors.json"
# A training seed. Nothing is counted here, and the packs are not chosen at random.
SEED, PACKS = 1000, 20
SYSTEM = "E"
# What the packs must show besides the attacks and the rules: the moments at which a sale, a use or
# fewer wrong codes change what is known.
MOMENTS = {
    "sale never recorded",
    "sale recorded between two checks",
    "sale recorded after a buyer was refused",
    "scan by another device before the use",
    "evidence that falls",
}
# Another computer may round the last digits in another way.
DIGITS = 9


def write(file: Path) -> None:
    model = replay.load_model(sees_codes=True)
    content = {
        "description": "Simulated packs, their checks in order, and the open alerts and the score "
        "after each check. Made by ml/vectors.py. The packs are chosen so that every attack, every "
        "rule and some rare moments occur, so nothing can be counted from them. Times are in UTC. "
        "raised_at and last_seen_at are numbers of checks, from 1. times: how often the evidence "
        "was new. value: the count in the evidence.",
        "seed": SEED,
        "model": model.forest.version,
        "packs": chosen(model),
    }
    file.write_text(json.dumps(content, indent=1, allow_nan=False) + "\n")


def chosen(model: replay.Model) -> list[dict]:
    """Each pack that shows something new, and then the first ones until there are enough."""
    described = [
        describe(number, each, model)
        for number, each in enumerate(simulate.run(simulate.load(), SEED), 1)
        if each.pack.checks
    ]
    seen: set[str] = set()
    new, others = [], []
    for pack in described:
        shown = shows(pack)
        (others if shown <= seen else new).append(pack)
        seen |= shown
    if missing := {*simulate.load().attacks, *replay.SEVERITY, *MOMENTS} - seen:
        raise ValueError(f"no pack of this seed shows {sorted(missing)}")
    if len(new) > PACKS:
        raise ValueError(f"{len(new)} packs are needed to show everything")
    return sorted(new + others[: PACKS - len(new)], key=lambda pack: pack["number"])


def shows(pack: dict) -> set[str]:
    checks = pack["checks"]
    found = {rule for check in checks for rule in check["open"]}
    found.add(pack["attack"] or "honest")
    moments = {
        "sale never recorded": pack["sale_at"] is None,
        "sale recorded between two checks": recorded_after(checks[0], pack, checks),
        "sale recorded after a buyer was refused": any(
            check["result"] == "NO_SALE" and recorded_after(check, pack, checks) for check in checks
        ),
        "scan by another device before the use": pack["used_at"] is not None
        and any(
            check["stage"] == "SCAN"
            and check["device"] != pack["used_by"]
            and moment(check["at"]) < moment(pack["used_at"])
            for check in checks
        ),
        "evidence that falls": any(
            earlier["open"][rule]["value"] > later["open"][rule]["value"]
            for earlier, later in pairwise(checks)
            for rule in earlier["open"]
            if rule != replay.SCORE
        ),
    }
    return found | {name for name in MOMENTS if moments[name]}


def recorded_after(check: dict, pack: dict, checks: list[dict]) -> bool:
    """Whether the sale was recorded after this check and by the last one."""
    if pack["sale_at"] is None:
        return False
    return moment(check["at"]) < moment(pack["sale_at"]) <= moment(checks[-1]["at"])


def moment(text: str) -> datetime:
    return datetime.fromisoformat(text)


def describe(number: int, simulated: simulate.Simulated, model: replay.Model) -> dict:
    pack = simulated.pack
    numbers = {check.at: place for place, check in enumerate(pack.checks, 1)}
    values = measures.Values(rules.WRONG_CODES, rules.DEVICES, rules.SCANS, model.limit)
    system = replay.load().systems[SYSTEM]
    checks = []
    for place, check in enumerate(pack.checks, 1):
        cut = replace(simulated, pack=replace(pack, checks=pack.checks[:place]))
        peaks = replay.peaks(cut, model)
        warning = measures.warned(peaks, system, values)
        checks.append(
            {
                "at": check.at.isoformat(),
                "device": check.device,
                "stage": check.stage,
                "code_result": check.code_result,
                "result": check.result,
                "score": round(peaks.changes[replay.SCORE][-1][1], DIGITS),
                "open": {
                    rule: {
                        "severity": replay.SEVERITY[rule],
                        "value": raised.value,
                        "raised_at": numbers[raised.changes[0]],
                        "last_seen_at": numbers[raised.changes[-1]],
                        "times": len(raised.changes),
                    }
                    for rule, raised in (warning.rules.items() if warning else ())
                },
            }
        )
    return {
        "number": number,
        "attack": simulated.attack,
        "sale_at": pack.sale_at.isoformat() if pack.sale_at else None,
        "used_at": pack.used_at.isoformat() if pack.used_at else None,
        "used_by": pack.used_by,
        "checks": checks,
    }


if __name__ == "__main__":
    write(FILE)
