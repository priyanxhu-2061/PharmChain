"""Makes results/performance/tables.md from the JSON files beside it, which measure.py wrote.
Nothing is measured and nothing is asked here: every figure is worked out from the stored times.
"""

import json
from collections import Counter
from dataclasses import dataclass
from math import ceil
from pathlib import Path

FOLDER = Path(__file__).parents[1] / "results" / "performance"
TABLES = "tables.md"
# With fewer times, the 95th percentile would be the largest or nearly so.
ENOUGH = 20
# Of one processor. This program is one Python process, which can use hardly more than one.
BUSY = 0.8


class Refused(Exception):
    """Its text is for the person at the keyboard."""


# --- Figures ---


def median(times: list[float]) -> float:
    ordered = sorted(times)
    half = len(ordered) // 2
    return ordered[half] if len(ordered) % 2 else (ordered[half - 1] + ordered[half]) / 2


def percentile_95(times: list[float]) -> float | None:
    """By nearest rank: a time that was measured, at or below which at least 95 % of all lie."""
    if len(times) < ENOUGH:
        return None
    # In whole numbers, because 0.95 * 20 is not exactly 19.
    return sorted(times)[ceil(95 * len(times) / 100) - 1]


@dataclass(frozen=True)
class Summary:
    planned: int
    sent: int
    complete: int
    others: Counter
    median: float | None
    p95: float | None
    smallest: float | None
    largest: float | None
    per_second: float | None
    # Processors at work on average: seconds of work in a second.
    program: float | None
    computer: float | None


def summary(level: dict) -> Summary:
    """All rounds of one level together."""
    rounds = level["rounds"]
    times = [time for each in rounds for time in each["times_ms"]]
    others = Counter()
    for each in rounds:
        others.update(each["others"])
    seconds = sum(each["seconds"] for each in rounds)

    def rate(amounts: list[float | None]) -> float | None:
        return sum(amounts) / seconds if seconds and None not in amounts else None

    return Summary(
        planned=sum(each["planned"] for each in rounds),
        sent=sum(each["sent"] for each in rounds),
        complete=len(times),
        others=others,
        median=median(times) if times else None,
        p95=percentile_95(times),
        smallest=min(times, default=None),
        largest=max(times, default=None),
        per_second=rate([len(times)]),
        program=rate([each["program_processor_seconds"] for each in rounds]),
        computer=rate([each["computer_processor_seconds"] for each in rounds]),
    )


# --- The text ---

INTRO = """\
# Times of the running system

Made from the JSON files in this folder by `bash app.sh measure --tables`. No figure is typed by
hand.

**Four organisations share one computer here**, with their peers, gateways, the API, the database
and the program that measures. Between real organisations there would be a network, which takes
longer. The figures hold for the computer in each heading, and are no promise for another one.

How it was measured:

- A time runs from the sending of a request to its complete answer, as the measuring program sees
  it. Only complete and right answers have a time. All others are counted in the last column, by
  their HTTP status and code: 202 means that the ledger had not confirmed the write yet.
- “At the same time” is the number of workers. Each sends its next request as soon as its last one
  is answered (a closed loop). So a slow system also gets fewer requests, and the times do not show
  what happens when more and more arrive.
- Each level was measured in several rounds, in an order that changes from round to round.
  Connections were opened, and each kind of request was sent at least once, before anything was
  counted.
- The median is the time in the middle. 95 % of the answers took at most the 95th percentile
  (nearest rank); it is not given for fewer than 20 answers.
- “Complete in a second” divides the complete answers by the time from the first sending to the last
  answer of each round.
- “Processors at work” is the average during the level: of this program alone, and of the whole
  computer with everything on it.
- Unless a heading says otherwise, requests went straight to the API on port 8000, without
  encryption and **without the web server's limit** of 5 checks a second for one address.
"""

STAYS = (
    "The packs that a run adds can never be removed from the ledger, only with the whole system."
)

WRITE = (
    "Each complete answer is one transaction that the ledger has committed: the API answers so "
    "only then. A single write waits up to {seconds:g} s for its block, because the ledger closes "
    "a block after {seconds:g} s or with {transactions} transactions. Several at the same time "
    "share a block."
)
# The parts in the order of the run: heading, what differs from row to row, and what is to be said.
PARTS = {
    "register": ("Registration of packs, one request at a time", "Packs in the request", WRITE),
    "ship": ("Shipment of packs, one request at a time", "Packs in the shipment", WRITE),
    "accept": ("Acceptance of a shipment, one request at a time", "Packs in the shipment", WRITE),
    "sale": ("Sale of a pack", "At the same time", WRITE),
    "use": ("Use of a scratch code", "At the same time", WRITE),
    "check": (
        "Check of a label, {pack} pack",
        "At the same time",
        "The API reads the ledger twice for each check, stores the check and judges the pack. "
        "It writes nothing to the ledger. Measured straight at the API, without the web server's "
        "limit of 5 checks a second for one address.",
    ),
    "alone": (
        "One buyer alone, check of a label through the web server",
        "At the same time",
        "This is nearest to what a person waits for: over HTTPS on port 5173, with pauses that "
        "keep within the web server's limit. The page itself, the camera and a real network are "
        "not in it.",
    ),
    "judge": (
        "Judging a pack, in the test database",
        "Checks of the pack",
        "The application's own function, called directly and not through the API. The test "
        "database is nearly empty and kept in memory, so the real one can be slower.",
    ),
}


def table(head: list[str], rows: list[list[str]]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join(f"| {' | '.join(line)} |" for line in lines)


def shown(value: float | None, instead: str = "none") -> str:
    """Milliseconds, with about three digits."""
    if value is None:
        return instead
    return f"{value:.0f}" if value >= 100 else f"{value:.1f}"


def rate(value: float | None) -> str:
    return "not known" if value is None else f"{value:.2f}"


def row(level: dict) -> list[str]:
    found = summary(level)
    others = [f"{kind}: {count}" for kind, count in sorted(found.others.items())]
    if found.sent < found.planned:
        others.append(f"not sent: {found.planned - found.sent}")
    return [
        str(level["size"] or level["at_once"]),
        str(found.complete),
        shown(found.median),
        shown(found.p95, "too few" if found.complete else "none"),
        shown(found.smallest),
        shown(found.largest),
        # Its pauses would be in it.
        "-" if level["part"] == "alone" else rate(found.per_second),
        rate(found.program),
        rate(found.computer),
        ", ".join(others) or "none",
    ]


def part(result: dict, name: str, pack: str | None, where: str) -> str:
    title, first, said = PARTS[name]
    levels = [each for each in result["levels"] if (each["part"], each["pack"]) == (name, pack)]
    levels.sort(key=lambda level: (level["size"] or 0, level["at_once"]))
    head = [
        first, "Complete answers", "Median (ms)", "95th percentile (ms)", "Smallest (ms)",
        "Largest (ms)", "Complete in a second", "Processors at work: this program",
        "Processors at work: computer", "Other answers",
    ]  # fmt: skip
    blocks = [
        f"### {title.format(pack=pack)} ({where})",
        said.format(**result["block"]),
        table(head, [row(level) for level in levels]),
    ]
    busy = [row(level)[0] for level in levels if (summary(level).program or 0) >= BUSY]
    if busy:
        blocks.append(
            f"**{first} {', '.join(busy)}: the measuring program was busy itself, so it may "
            "have been the limit there and not the system.**"
        )
    return "\n\n".join(blocks)


def height(moment: dict | None) -> str:
    heights = sorted(set(((moment or {}).get("heights") or {}).values()))
    # The peers can be a block apart for a moment.
    return " to ".join(map(str, heights)) or "not read"


def one_run(result: dict) -> str:
    kind = "complete run" if result["kind"] == "complete" else "short trial run"
    if not result["complete"]:
        kind += ", INCOMPLETE"
    where = f"{result['name']}, {result['date']}, {kind}, four organisations on one computer"
    computer, versions, block = result["computer"], result["versions"], result["block"]
    commit = result["commit"] + " with changes" * result["changed_files"]
    facts = [
        ["Processor", f"{computer['processor']}, {computer['processors']} processors"],
        ["Memory", f"{computer['memory_gib']} GiB"],
        ["Kernel", computer["kernel"]],
        ["Docker", versions["docker"]],
        ["Hyperledger Fabric", versions["fabric"]],
        ["PostgreSQL", versions["postgresql"]],
        ["Python", f"{versions['python_api']} (API), {versions['python_program']} (this program)"],
        ["Commit of the project folder", commit],
        ["A block closes", f"after {block['seconds']:g} s or with {block['transactions']} writes"],
        ["Ledger height", f"{height(result['before'])} before, {height(result['after'])} after"],
        ["Processes waiting before the run (load average)", str(result["load_before"])],
        ["Time of the whole run", f"{result['minutes']} minutes"],
    ]  # fmt: skip
    blocks = [f"## {where}"]
    if not result["complete"]:
        blocks.append(
            f"**This run is INCOMPLETE ({result['stopped']}).** Parts are missing, or have fewer "
            "requests than planned."
        )
    blocks += [table(["", ""], facts), effect(result), *warnings(result)]
    seen = dict.fromkeys((each["part"], each["pack"]) for each in result["levels"])
    order = list(PARTS)
    for name, pack in sorted(seen, key=lambda key: (order.index(key[0]), key[1] != "unused")):
        blocks.append(part(result, name, pack, where))
    return "\n\n".join(blocks)


def what_was_added(result: dict) -> str:
    """From the readings before and after. The plan is never told as if it had happened."""
    planned = f"{result['planned']['packs']} packs in {result['planned']['transactions']}"
    before, after = result["before"], result["after"] or {}
    if not after.get("rows") or not after.get("transactions"):
        return (
            f"How much was added for ever could not be read. Planned were {planned} transactions."
        )
    packs = after["rows"]["medicine_units"] - before["rows"]["medicine_units"]
    writes = after["transactions"]["COMMITTED"] - before["transactions"]["COMMITTED"]
    said = f"Added for ever: {packs} packs in {writes} transactions. Planned were {planned}."
    if result["waiting"]:
        said += (
            f" Another {result['waiting']} writes have no known outcome and may be on the ledger "
            "too; packs that such a write registers are among those named."
        )
    return said


def effect(result: dict) -> str:
    before = (result["before"] or {}).get("rows") or {}
    after = (result["after"] or {}).get("rows") or {}
    rows = [
        [
            name,
            str(before.get(name, "not read")),
            str(planned),
            str(after[name] - before[name]) if name in before and name in after else "not read",
        ]
        for name, planned in result["planned"]["rows"].items()
    ]
    return f"{STAYS} {what_was_added(result)} Rows in the database:\n\n" + table(
        ["Table", "Before", "To be added", "Added"], rows
    )


def warnings(result: dict) -> list[str]:
    found = result["alerts"]
    said = []
    if found["of_this_run"] is None:
        said.append("**Whether this run raised alerts could not be read at its end.**")
    elif found["of_this_run"] or found["after"] != found["before"]:
        said.append(
            f"**The regulator had {found['before']} open alerts before and {found['after']} after; "
            f"{found['of_this_run']} are about packs of this run.** None was expected."
        )
    else:
        said.append(f"No alert was raised: {found['before']} were open before and after.")
    if result["waiting"]:
        said.append(
            f"**{result['waiting']} writes had no known outcome at the end.** After five minutes, "
            "`bash app.sh reconcile` settles them."
        )
    if result["not_judged"]:
        said.append(
            f"**{result['not_judged']} checks were answered without the pack being judged**, "
            "because too many came at once or the database was slow. Their times leave the "
            "judging out."
        )
    elif result["not_judged"] is None:
        said.append("**Whether every check was judged could not be read from the API's log.**")
    return said


def make(results: list[dict]) -> str:
    return "\n\n".join([INTRO.rstrip(), *map(one_run, results)]) + "\n"


# --- Files ---


def write(check: bool) -> None:
    files = sorted(FOLDER.glob("*.json"))
    if not files:
        raise Refused("Nothing was measured yet: results/performance holds no JSON file.")
    made = make([json.loads(file.read_text(encoding="utf-8")) for file in files])
    file = FOLDER / TABLES
    if not check:
        file.write_text(made, encoding="utf-8", newline="\n")
        print(f"results/performance/{TABLES} has {len(files)} run(s).")
    elif not file.is_file() or file.read_bytes() != made.encode():
        raise Refused(
            f"results/performance/{TABLES} is not what the JSON files give. Nothing was changed. "
            "Run: bash app.sh measure --tables"
        )
    else:
        print(f"results/performance/{TABLES} is the same, byte for byte.")
