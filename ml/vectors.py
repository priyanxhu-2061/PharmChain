"""Writes docs/replay-vectors.json: simulated packs, and the alerts that replay.py and measures.py
expect to be open after each check. The tests of the API put the same checks into its database and
compare. So what Phase 7 measures is what really runs.

    cd ml && PYTHONPATH=../backend uv run --locked python vectors.py
"""

import json
from dataclasses import replace
from pathlib import Path

import measures
import replay
import simulate
from app.detection import forest, rules

FILE = Path(__file__).parents[1] / "docs" / "replay-vectors.json"
# A training seed. Nothing is counted here, and the packs are not chosen at random.
SEED, PACKS = 1000, 20
SYSTEM = "E"
# Another computer may round the last digits in another way.
DIGITS = 9


def write(file: Path) -> None:
    model = forest.load(forest.MODEL)
    content = {
        "description": "Simulated packs, their checks in order, and the open alerts and the score "
        "after each check. Made by ml/vectors.py. The packs are chosen so that every attack and "
        "every rule occurs, so nothing can be counted from them. Times are in UTC. raised_at and "
        "last_seen_at are numbers of checks, from 1. times: how often the evidence was new. value: "
        "the count in the evidence.",
        "seed": SEED,
        "model": model.version,
        "packs": chosen(model),
    }
    file.write_text(json.dumps(content, indent=1, allow_nan=False) + "\n")


def chosen(model: forest.Forest) -> list[dict]:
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
    if missing := {*simulate.load().attacks, *replay.SEVERITY} - seen:
        raise ValueError(f"no pack of this seed shows {sorted(missing)}")
    if len(new) > PACKS:
        raise ValueError(f"{len(new)} packs are needed to show everything")
    return sorted(new + others[: PACKS - len(new)], key=lambda pack: pack["number"])


def shows(pack: dict) -> set[str]:
    found = {rule for check in pack["checks"] for rule in check["open"]}
    late = pack["sale_at"] is None or pack["sale_at"] > pack["checks"][0]["at"]
    return found | {pack["attack"] or "honest", "sale late" if late else "sale first"}


def describe(number: int, simulated: simulate.Simulated, model: forest.Forest) -> dict:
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
