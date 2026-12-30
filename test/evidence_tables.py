"""For evidence.py: joins test/evidence.toml with the results of the tests, and makes
results/tests/tables.md from it. Nothing is run and nothing is asked here.
"""

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).parents[1]
LINES = ROOT / "test" / "evidence.toml"
FOLDER = ROOT / "results" / "tests"
RESULTS, TABLES = "evidence.json", "tables.md"
# From the best to the worst. Of a test with several sets of values, the worst counts.
ORDER = ("passed", "skipped", "failed")
MISSING = "did not run"

UNIT, PRETENDED = "unit", "API with a pretended ledger"
RUNNING, BROWSER = "running system", "browser, on the running system"
# Where the tests of each suite are, and at which level they test.
SUITES = {
    "contract": ("chaincode/test/", UNIT),
    "gateway": ("gateway/test/", UNIT),
    "api": ("backend/tests/", PRETENDED),
    "pages": ("frontend/src/", UNIT),
    "ml": ("ml/tests/", UNIT),
    "network": ("e2e/test/", RUNNING),
    "system": ("test/app.test.sh", RUNNING),
    "browser": ("frontend/e2e/", BROWSER),
}
# Tests of the API's folder that call no API.
UNITS = {f"backend/tests/{name}.py" for name in ("test_forest", "test_measure")}


class Refused(Exception):
    """Its text is for the person at the keyboard."""


@dataclass(frozen=True)
class NamedTest:
    file: str
    name: str

    def __str__(self) -> str:
        return f"{self.file}: {self.name}"

    @property
    def suite(self) -> str:
        return next(name for name, (place, _) in SUITES.items() if self.file.startswith(place))

    @property
    def level(self) -> str:
        return UNIT if self.file in UNITS else SUITES[self.suite][1]


@dataclass(frozen=True)
class Line:
    id: str
    says: str
    shows: str | None
    tests: tuple[NamedTest, ...]
    not_tested: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Evidence:
    lines: tuple[Line, ...]
    elsewhere: tuple[tuple[str, str], ...]

    @property
    def tests(self) -> dict[str, NamedTest]:
        """Each once: a test may be named in several lines."""
        return {str(test): test for line in self.lines for test in line.tests}


# --- test/evidence.toml ---


def reasons(entries: list[dict], place: str) -> tuple[tuple[str, str], ...]:
    for entry in entries:
        if set(entry) != {"what", "why"} or not all(str(each).strip() for each in entry.values()):
            raise Refused(f'{place}: "not tested here" needs "what" and "why", the reason.')
    return tuple((entry["what"], entry["why"]) for entry in entries)


def one_test(text: str, place: str) -> NamedTest:
    file, found, name = text.partition(": ")
    if not found or not name or not any(file.startswith(start) for start, _ in SUITES.values()):
        raise Refused(f'{place}: "{text}" is not "file: name" with a file of a known suite.')
    return NamedTest(file, name)


def read(file: Path = LINES) -> Evidence:
    try:
        content = tomllib.loads(file.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as fault:
        raise Refused(f"{file.name} cannot be read: {type(fault).__name__}.") from None
    lines = []
    for entry in content.get("line", []):
        place = f"{file.name}, line {entry.get('id', '(without an id)')}"
        known = {"id", "says", "shows", "tests", "not_tested"}
        if not {"id", "says"} <= set(entry) <= known:
            raise Refused(f'{place}: needs "id" and "says", and knows only {sorted(known)}.')
        tests = tuple(one_test(each, place) for each in entry.get("tests", []))
        not_tested = reasons(entry.get("not_tested", []), place)
        if not tests and not not_tested:
            raise Refused(f'{place}: names no test, and does not say why ("not_tested").')
        if bool(tests) != bool(entry.get("shows", "").strip()):
            raise Refused(f'{place}: "shows" says what its tests show, and only that.')
        if len(set(tests)) != len(tests):
            raise Refused(f"{place}: names a test twice.")
        lines.append(Line(entry["id"], entry["says"], entry.get("shows"), tests, not_tested))
    if not lines or len({line.id for line in lines}) != len(lines):
        raise Refused(f"{file.name}: has no line, or two with the same id.")
    return Evidence(tuple(lines), reasons(content.get("elsewhere", []), file.name))


# --- Does a named test exist? ---

STRING = re.compile(r"""(['"`])((?:\\.|(?!\1).)*)\1""")
# What a title gets only when the test runs: "${name}", "%s" and "$name" with their values.
FILLED_IN = re.compile(r"\$\{[^}]*\}|%[sdifjo]|\$[a-z][\w.]*")
CHECK = re.compile(r'^\s*echo "ok: (.*)"$', re.M)
SHELL = re.compile(r"\$\(.*\)")


def system_checks(script: str) -> list[str]:
    """The names of the checks of app.test.sh in their order. "*" stands for what the script works
    out."""
    return [SHELL.sub("*", name) for name in CHECK.findall(script)]


def exists(test: NamedTest, root: Path = ROOT) -> bool:
    file = root / test.file
    if not file.is_file():
        return False
    source = file.read_text(encoding="utf-8")
    if file.suffix == ".py":
        return re.search(rf"^def {re.escape(test.name)}\(", source, re.M) is not None
    if file.suffix == ".sh":
        return test.name in system_checks(source)
    for _, written in STRING.findall(source):
        fixed = FILLED_IN.split(re.sub(r"\\(.)", r"\1", written))
        # A title of nearly nothing but values would fit any name.
        if len("".join(fixed)) >= 8 and re.fullmatch(".+".join(map(re.escape, fixed)), test.name):
            return True
    return False


def check_names(evidence: Evidence, root: Path = ROOT) -> None:
    if unknown := [name for name, test in evidence.tests.items() if not exists(test, root)]:
        raise Refused("These tests do not exist:\n" + "\n".join(f"  {name}" for name in unknown))


# --- The join ---


def outcome(test: NamedTest, stored: dict) -> str:
    return stored["results"].get(str(test), MISSING)


def line_result(line: Line, stored: dict) -> str:
    if not line.tests:
        return "not tested here"
    seen = {outcome(test, stored) for test in line.tests}
    return next(each for each in ("failed", MISSING, "skipped", "passed") if each in seen)


def problems(evidence: Evidence, stored: dict) -> list[str]:
    """Why the run is no evidence. Empty if every named test and every suite passed."""
    found = [
        f"{line.id}: {outcome(test, stored)}: {test}"
        for line in evidence.lines
        for test in line.tests
        if outcome(test, stored) != "passed"
    ]
    for name, suite in stored["suites"].items():
        if suite["failed"]:
            found.append(f"Suite {name}: {len(suite['failed'])} failed")
            found += [f"  {each}" for each in suite["failed"]]
        elif not suite["ended_well"]:
            found.append(f"Suite {name}: ended with an error")
    return found


# --- The text ---


def cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def table(heads: list[str], rows: list[list]) -> str:
    lines = [heads, ["---"] * len(heads), *rows]
    return "\n".join("| " + " | ".join(map(cell, line)) + " |" for line in lines)


def shown(result: str) -> str:
    return result if result == "passed" else f"**{result}**"


INTRO = """\
# Requirements and their tests

Made by `bash app.sh evidence` from `test/evidence.toml` and the results in `evidence.json`. No
result is typed by hand.

A passed test shows what it does, on the computer below and with this version. It does not show that
a requirement is met in every case, or that the system is secure. “What the tests show” says how far
the tests of a line go.

The levels:

- **unit**: one part alone, with pretended neighbours. The contract runs on a pretended ledger, and
  the pages run in a pretended browser.
- **API with a pretended ledger**: requests to the whole API with a real PostgreSQL. The ledger's
  answers are made up.
- **running system**: the containers of this computer, with the real ledger. All four organisations
  are on it.
- **browser, on the running system**: the pages in Chromium, with the same system behind them."""


def the_run(stored: dict) -> str:
    computer, versions = stored["computer"], stored["versions"]
    changed = ", with changes that were not committed" if stored["changed_files"] else ""
    rows = [
        ["Date", stored["date"]],
        ["Version of the project", f"commit {stored['commit']}{changed}"],
        ["Computer", f"{computer['processor']}, {computer['processors']} processors, "
                     f"{computer['memory_gib']} GiB, kernel {computer['kernel']}"],
        *([name, version] for name, version in versions.items()),
        ["Time", f"{stored['minutes']} minutes"],
    ]  # fmt: skip
    suites = [
        [name, f"`{suite['command']}`", suite["passed"], len(suite["failed"]),
         len(suite["skipped"]), "yes" if suite["ended_well"] else "**no**", suite["seconds"]]
        for name, suite in stored["suites"].items()
    ]  # fmt: skip
    heads = ["Suite", "Command", "Passed", "Failed", "Skipped", "Ended well", "Seconds"]
    skipped = [f"- {each}" for suite in stored["suites"].values() for each in suite["skipped"]]
    parts = ["## The run", table(["", ""], rows), "All tests of each suite, named below or not:"]
    parts.append(table(heads, suites))
    if skipped:
        parts.append("Skipped, so not run:\n\n" + "\n".join(skipped))
    return "\n\n".join(parts)


def not_tested(line: Line) -> str:
    return " ".join(f"{what}: {why.rstrip('.')}." for what, why in line.not_tested) or "-"


def the_lines(evidence: Evidence, stored: dict) -> str:
    overview = [
        [line.id, line.says, line.shows or "-", not_tested(line), len(line.tests),
         shown(line_result(line, stored))]
        for line in evidence.lines
    ]  # fmt: skip
    heads = ["", "Requirement", "What the tests show", "Not tested here", "Tests", "Result"]
    each_test = [
        [line.id, test.level, f"`{test.file}`", test.name, shown(outcome(test, stored))]
        for line in evidence.lines
        for test in line.tests
    ]
    return "\n\n".join(
        [
            "## Requirements and security cases",
            "F1 to F10 and N1 to N6 are the requirements of the design (section 2), and S1 to S7 "
            "its security cases (section 12).",
            table(heads, overview),
            "## The tests of each line",
            table(["", "Level", "File", "Test", "Result"], each_test),
            "## Not tested in this run",
            table(["What", "Why"], [list(each) for each in evidence.elsewhere]),
        ]
    )


def known(audit: dict) -> str:
    if audit["not_done"]:
        return f"**not done**: {audit['not_done']}"
    if not audit["found"]:
        return "none known"
    return "**" + ", ".join(f"{each['package']} ({each['what']})" for each in audit["found"]) + "**"


def the_audits(audits: list[dict]) -> str:
    rows = [
        [audit["what"], audit["tool"], audit["date"],
         "-" if audit["packages"] is None else audit["packages"], known(audit)]
        for audit in audits
    ]  # fmt: skip
    return "\n\n".join(
        [
            "## Known vulnerabilities of the packages",
            "Only what the public lists knew at that time, and only the packages that the finished "
            "programs need: not those for building and testing, and not the images of the "
            "containers. “None known” does not mean that there are none.",
            table(["Packages of", "Tool", "Date", "Looked at", "Vulnerabilities"], rows),
        ]
    )


def the_containers(containers: list[dict]) -> str:
    rows = [
        [each["name"], "yes" if each["running"] else "no",
         ", ".join(f"{port['address']}:{port['port']} to {port['inside']}"
                   for port in each["published"]) or "none",
         ", ".join(each["inside_only"]) or "-"]
        for each in containers
    ]  # fmt: skip
    return "\n\n".join(
        [
            "## Containers and their open ports",
            "All containers of the network and the application at the end of the run. A port at "
            "127.0.0.1 is reached from this computer only. A port “inside only” is named by the "
            "image, and other containers on the same Docker network can reach it. A container can "
            "listen on more ports than its image names.",
            table(["Container", "Runs", "Open on this computer", "Inside only"], rows),
        ]
    )


def the_rest(added: dict) -> str:
    rows = [[name, count] for name, count in added.items()]
    return "\n\n".join(
        [
            "## What the run left behind",
            "More rows in the database, and more blocks on the ledger, at the end than at the "
            "beginning. The blocks can never be removed. The packs of the suite “network” are on "
            "the ledger only, so no row counts them.",
            table(["", "Added"], rows),
        ]
    )


def page(evidence: Evidence, stored: dict) -> str:
    parts = [INTRO]
    if found := problems(evidence, stored):
        parts.append(
            "**This run is not complete evidence:**\n\n"
            + "\n".join(f"- {each.strip()}" for each in found)
        )
    parts += [
        the_lines(evidence, stored),
        the_run(stored),
        the_audits(stored["audits"]),
        the_containers(stored["containers"]),
        the_rest(stored["added"]),
    ]
    return "\n\n".join(parts) + "\n"


# --- Files ---


def write(check: bool, folder: Path = FOLDER) -> list[str]:
    """Makes the tables from what is stored, or compares them. Gives what is wrong with the run."""
    file, stored = folder / TABLES, folder / RESULTS
    if not stored.is_file():
        raise Refused(f"There is no {RESULTS} in results/tests yet. Run: bash app.sh evidence")
    evidence = read()
    check_names(evidence)
    content = json.loads(stored.read_text(encoding="utf-8"))
    made = page(evidence, content)
    if not check:
        file.write_text(made, encoding="utf-8", newline="\n")
        print(f"results/tests/{TABLES} is made.")
    elif not file.is_file() or file.read_bytes() != made.encode():
        raise Refused(
            f"results/tests/{TABLES} is not what evidence.toml and {RESULTS} give. Nothing was "
            "changed. Run: bash app.sh evidence --tables"
        )
    else:
        print(f"results/tests/{TABLES} is the same, byte for byte.")
    return problems(evidence, content)
