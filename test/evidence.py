"""Runs all tests and links them to the requirements: "bash app.sh evidence".
Tables from the last run: "bash app.sh evidence --tables [--check]".

Which test shows what is in evidence.toml. Three of the suites use the running system and leave data
behind that can never be removed from the ledger. So it says so beforehand, and goes on only when
the person has typed the word. The output of the tests goes to a temporary folder, and only names,
counts and results of tests are stored: never a message, which could quote a secret.

Beside it: evidence_tables.py joins and makes the tables, and node-report.mjs reports for Node.
"""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import evidence_tables as tables
from evidence_tables import ROOT, Refused
from measure_machine import ORGS, TABLES, Machine, Stop

WORD = "evidence"
LONGEST_SECONDS = 3600
PIP_AUDIT = "pip-audit@2.10.1"

Results = dict[str, str]


# --- What the suites report ---


def worst(seen: list[tuple[str, str]]) -> Results:
    """One result for each name: a test with several sets of values passed if all of them did."""
    results: Results = {}
    for name, result in seen:
        earlier = results.get(name, "passed")
        results[name] = max(earlier, result, key=tables.ORDER.index)
    return results


def from_pytest(report: Path, folder: str) -> list[tuple[str, str]]:
    seen = []
    for case in ElementTree.parse(report).iter("testcase"):
        bad = case.find("failure") is not None or case.find("error") is not None
        result = "failed" if bad else "skipped" if case.find("skipped") is not None else "passed"
        # A file that cannot be read has no class, and its name in the place of the test's.
        module = case.get("classname") or case.get("name", "")
        name = case.get("name", "").partition("[")[0]
        seen.append((f"{folder}/{module.replace('.', '/')}.py: {name}", result))
    return seen


def from_node(report: Path, folder: str) -> list[tuple[str, str]]:
    seen = []
    for line in report.read_text(encoding="utf-8").splitlines():
        each = json.loads(line)
        built = Path(each["file"]).relative_to(ROOT / folder / "build")
        seen.append((f"{folder}/{built.with_suffix('.ts')}: {each['name']}", each["result"]))
    return seen


def from_vitest(report: Path, folder: str) -> list[tuple[str, str]]:
    seen = []
    for file in json.loads(report.read_text(encoding="utf-8"))["testResults"]:
        place = str(Path(file["name"]).relative_to(ROOT))
        if file["status"] == "failed" and not file["assertionResults"]:
            seen.append((f"{place}: (the whole file)", "failed"))
        for each in file["assertionResults"]:
            result = each["status"] if each["status"] in ("passed", "failed") else "skipped"
            seen.append((f"{place}: {each['title']}", result))
    return seen


def from_playwright(report: Path, folder: str) -> list[tuple[str, str]]:
    # "flaky" passed only at a second try.
    known = {"expected": "passed", "unexpected": "failed", "flaky": "failed", "skipped": "skipped"}
    seen = []

    def look(suite: dict) -> None:
        for spec in suite.get("specs", []):
            for each in spec["tests"]:
                seen.append((f"{folder}/{spec['file']}: {spec['title']}", known[each["status"]]))
        for inner in suite.get("suites", []):
            look(inner)

    for suite in json.loads(report.read_text(encoding="utf-8"))["suites"]:
        look(suite)
    return seen


def from_system(report: Path, folder: str) -> list[tuple[str, str]]:
    """app.test.sh prints "ok: name" after each check, and stops at the first that fails. So the
    one after the last "ok" has failed, and those after it did not run."""
    script = "test/app.test.sh"
    names = tables.system_checks((ROOT / script).read_text(encoding="utf-8"))
    output = report.read_text(encoding="utf-8", errors="replace")
    said = [line[4:] for line in output.splitlines() if line.startswith("ok: ")]
    seen = []
    for name in names:
        # "*" is what the script has worked out.
        if said and re.fullmatch(".+".join(map(re.escape, name.split("*"))), said[0]):
            said.pop(0)
            seen.append((f"{script}: {name}", "passed"))
        else:
            seen.append((f"{script}: {name}", "failed"))
            break
    return seen


# --- The suites ---


@dataclass(frozen=True)
class Suite:
    name: str
    # Shown in the tables: what a person types for the same tests.
    command: str
    # "{report}" is the place of the report, here and in the environment.
    arguments: tuple[str, ...]
    read: Callable[[Path, str], list[tuple[str, str]]]
    # Before the names of its files in the report.
    folder: str
    environment: tuple[tuple[str, str], ...] = ()
    # What it prints is its report.
    is_output: bool = False
    needs_passwords: bool = False
    # Tests that the environment above switches off. The tables name them.
    left_out: tuple[str, ...] = ()

    @property
    def place(self) -> Path:
        """Where it is started."""
        return ROOT / self.folder if self.arguments[0] == "npm" else ROOT


NPM = ("npm", "test")
FOR_PYTEST = (("PYTEST_ADDOPTS", '"--junitxml={report}"'),)
# This run replaces the files that this test compares, so it has nothing to say about them yet.
LATER = ("tests/test_evidence.py", "test_the_stored_tables_belong_to_the_stored_results")
FOR_API = (("PYTEST_ADDOPTS", f'"--junitxml={{report}}" --deselect={"::".join(LATER)}'),)
FOR_NODE = (
    (
        "NODE_OPTIONS",
        f'"--test-reporter={ROOT}/test/node-report.mjs" "--test-reporter-destination={{report}}"',
    ),
)
SUITES = {
    each.name: each
    for each in (
        Suite("api", "bash app.sh test", ("bash", "app.sh", "test"), from_pytest, "backend",
              FOR_API, left_out=(f"backend/{': '.join(LATER)}",)),
        Suite("ml", "bash app.sh test-ml", ("bash", "app.sh", "test-ml"), from_pytest, "ml",
              FOR_PYTEST),
        Suite("gateway", "(cd gateway && npm test)", NPM, from_node, "gateway", FOR_NODE),
        Suite("contract", "(cd chaincode && npm test)", NPM, from_node, "chaincode", FOR_NODE),
        # Two at a time, because another suite runs beside it.
        Suite("pages", "(cd frontend && npm test)",
              (*NPM, "--", "--maxWorkers=2", "--reporter=json", "--outputFile={report}"),
              from_vitest, "frontend"),
        Suite("network", "(cd e2e && npm test)", NPM, from_node, "e2e", FOR_NODE),
        Suite("system", "bash test/app.test.sh", ("bash", "test/app.test.sh"), from_system, "test",
              is_output=True),
        Suite("browser", "bash app.sh test-ui", ("bash", "app.sh", "test-ui"), from_playwright,
              "frontend/e2e", (("UI_REPORT", "{report}"),), needs_passwords=True),
    )
}  # fmt: skip
# Lanes run beside each other, and the suites of a lane one after another. Those on the running
# system are alone: they stop parts of it, and compare what happens at the same moment.
STAGES = (
    (("api",), ("ml", "gateway", "contract", "pages")),
    (("network",),),
    (("system",),),
    (("browser",),),
)


class Running:
    """Starts the suites, and ends them in order after a signal."""

    def __init__(self, folder: Path, passwords: dict[str, str]) -> None:
        self.folder = folder
        self.passwords = passwords
        self.stopped = threading.Event()
        self.lock = threading.Lock()
        self.processes: set[subprocess.Popen] = set()
        self.found: dict[str, tuple[list[tuple[str, str]], dict]] = {}

    def stop(self, *_: Any) -> None:
        """The first signal goes to every suite, once: a second one would cut off the clean-up of
        app.test.sh, which puts the running system back in order."""
        if self.stopped.is_set():
            return
        self.stopped.set()
        print("Stopping. The tests that run now still clean up.", file=sys.stderr, flush=True)
        with self.lock:
            for process in self.processes:
                interrupt(process)

    def environment(self, suite: Suite, report: Path) -> dict[str, str]:
        # Not those of "uv run", which started this program: the suites have their own.
        ours = {"VIRTUAL_ENV", "PYTHONPATH"}
        kept = {name: value for name, value in os.environ.items() if name not in ours}
        added = {name: value.replace("{report}", str(report)) for name, value in suite.environment}
        return kept | added | (self.passwords if suite.needs_passwords else {})

    def suite(self, suite: Suite) -> None:
        report, log = self.folder / f"{suite.name}.report", self.folder / f"{suite.name}.log"
        print(f"  {suite.name}: {suite.command}", flush=True)
        since = time.monotonic()
        with log.open("wb") as output:
            with self.lock:
                if self.stopped.is_set():
                    return
                process = subprocess.Popen(
                    [each.replace("{report}", str(report)) for each in suite.arguments],
                    cwd=suite.place,
                    env=self.environment(suite, report),
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    # So that Ctrl-C reaches it once, through stop().
                    start_new_session=True,
                )
                self.processes.add(process)
            try:
                process.wait(LONGEST_SECONDS)
            except subprocess.TimeoutExpired:
                interrupt(process)
                process.wait()
        with self.lock:
            self.processes.discard(process)
        try:
            seen = suite.read(log if suite.is_output else report, suite.folder)
            results = worst(seen)
        except (OSError, ValueError, KeyError, ElementTree.ParseError):
            seen, results = [], {}
        said = {
            "command": suite.command,
            "seconds": round(time.monotonic() - since),
            "passed": sum(result == "passed" for _, result in seen),
            "failed": sorted(name for name, result in results.items() if result == "failed"),
            "skipped": sorted(name for name, result in results.items() if result == "skipped"),
            "left_out": list(suite.left_out),
            "ended_well": process.returncode == 0 and bool(seen),
        }
        self.found[suite.name] = (seen, said)
        word = "ended well" if said["ended_well"] else "FAILED"
        print(f"  {suite.name}: {word}, {said['passed']} passed, {said['seconds']} s", flush=True)
        if not said["ended_well"] and not self.stopped.is_set():
            last = log.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]
            print("\n".join(f"    {line}" for line in last), flush=True)

    def lane(self, names: tuple[str, ...], suites: dict[str, Suite]) -> None:
        for name in names:
            if not self.stopped.is_set():
                self.suite(suites[name])

    def everything(self, stages: tuple, suites: dict[str, Suite]) -> None:
        for stage in stages:
            with ThreadPoolExecutor(len(stage)) as pool:
                for each in [pool.submit(self.lane, lane, suites) for lane in stage]:
                    each.result()


def interrupt(process: subprocess.Popen) -> None:
    """As Ctrl-C does: to the program and everything that it has started."""
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGINT)


@contextmanager
def signals(stop: Callable) -> Iterator[None]:
    numbers = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    earlier = {number: signal.signal(number, stop) for number in numbers}
    try:
        yield
    finally:
        for number, handler in earlier.items():
            signal.signal(number, handler)


# --- The packages and the containers ---


def stamp() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")


def output_of(arguments: list[str], place: Path = ROOT) -> str:
    """What it prints, also if it ends with an error: the audits do, when they find something."""
    done = subprocess.run(
        arguments, cwd=place, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300
    )
    return done.stdout


def npm_audit(folder: str, what: str) -> dict:
    audit = {"what": what, "tool": "npm audit", "date": stamp(), "packages": None, "found": []}
    try:
        audit["tool"] = f"npm audit {output_of(['npm', '--version']).strip()}"
        said = json.loads(output_of(["npm", "audit", "--omit=dev", "--json"], ROOT / folder))
        # What it says if the service gave no answer has neither of the two.
        found, counts = said["vulnerabilities"], said["metadata"]["vulnerabilities"]
        if counts["total"] != len(found):
            raise ValueError
        packages = json.loads((ROOT / folder / "package-lock.json").read_text())["packages"]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return audit | {"not_done": "npm audit got no usable answer from its service"}
    needed = [name for name, each in packages.items() if name and not each.get("dev")]
    listed = [{"package": name, "what": each["severity"]} for name, each in sorted(found.items())]
    return audit | {"packages": len(needed), "found": listed, "not_done": None}


def pip_audit() -> dict:
    tool = f"pip-audit {PIP_AUDIT.partition('@')[2]}"
    audit = {"what": "backend (API)", "tool": tool, "date": stamp(), "packages": None, "found": []}
    exported = ["uv", "export", "-q", "--locked", "--no-dev", "--no-hashes", "--no-emit-project"]
    asked = ["uvx", "-q", PIP_AUDIT, "--no-deps", "--disable-pip", "--progress-spinner", "off"]
    try:
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "requirements.txt"
            file.write_text(output_of(exported, ROOT / "backend"))
            packages = json.loads(output_of([*asked, "-f", "json", "-r", str(file)]))[
                "dependencies"
            ]
        looked_at = [each for each in packages if "vulns" in each and "skip_reason" not in each]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return audit | {"not_done": "pip-audit got no usable answer from its service"}
    listed = [
        {"package": each["name"], "what": ", ".join(one["id"] for one in each["vulns"])}
        for each in looked_at
        if each["vulns"]
    ]
    left_out = len(packages) - len(looked_at)
    # An empty list is an answer about nothing.
    not_done = "pip-audit looked at no package" if not looked_at else None
    if left_out:
        not_done = f"{left_out} of {len(packages)} packages could not be looked up"
    return audit | {"packages": len(looked_at), "found": listed, "not_done": not_done}


def audits() -> list[dict]:
    folders = (("gateway", "gateway"), ("frontend", "frontend (pages)"),
               ("chaincode", "chaincode (contract)"))  # fmt: skip
    return [*(npm_audit(*each) for each in folders), pip_audit()]


def containers(machine: Machine) -> list[dict]:
    """Of our two Compose projects only: what else runs on this computer is nobody's business."""
    ids = []
    for project in ("medishield", "medishield-app"):
        label = f"label=com.docker.compose.project={project}"
        ids += machine.say("docker", "ps", "-aq", "--filter", label).split()
    found = []
    for each in json.loads(machine.say("docker", "inspect", *ids)):
        ports = each["NetworkSettings"]["Ports"] or {}
        published = [
            {"address": place["HostIp"], "port": place["HostPort"], "inside": inside}
            for inside, places in sorted(ports.items())
            for place in places or []
        ]
        found.append(
            {
                "name": each["Name"].lstrip("/"),
                "running": each["State"]["Running"],
                "published": published,
                "inside_only": sorted(inside for inside, places in ports.items() if not places),
            }
        )
    return sorted(found, key=lambda each: each["name"])


# --- The contract ---

# Prints the hashes of the compiled files and of the list of packages in a folder. The image of the
# contract has hardly any program but Node.
HASHES = """
const { readdirSync, readFileSync } = require("fs");
const { createHash } = require("crypto");
const hash = file => createHash("sha256").update(readFileSync(file)).digest("hex");
process.chdir(process.argv[1]);
const files = readdirSync("dist", { recursive: true, withFileTypes: true })
    .filter(each => each.isFile()).map(each => `${each.parentPath}/${each.name}`).sort();
for (const file of [...files, "package-lock.json"]) console.log(file, hash(file));
"""


def contract(machine: Machine) -> str:
    """The image of the contract that runs. Refuses if it holds other code than this folder: then
    the tests on the running system would be about another version than the tables say. Only reads;
    the folder is compiled into a temporary one."""
    with tempfile.TemporaryDirectory() as folder:
        compiler = "chaincode/node_modules/.bin/tsc"
        machine.say(compiler, "--project", "chaincode", "--outDir", f"{folder}/dist")
        shutil.copy(ROOT / "chaincode" / "package-lock.json", folder)
        here = machine.say("node", "-e", HASHES, folder)
    for org in ORGS:
        there = machine.say(
            "docker", "exec", f"{org}-medishield", "node", "-e", HASHES, "/opt/chaincode"
        )
        if there != here:
            raise Refused(
                f"The contract of {org} runs other code than this folder has. Nothing was run. "
                "To deploy it: bash network/network.sh deploy"
            )
    names = {
        machine.say("docker", "inspect", "-f", "{{.Config.Image}}", f"{org}-medishield")
        for org in ORGS
    }
    return ", ".join(sorted(names))


# --- The API ---

# All of our own code in its image (backend/Dockerfile). Compiled files are made there.
API_FOLDERS = ("app", "alembic")
COMPILED = "__pycache__"


def api_files_here() -> dict[str, str]:
    backend = ROOT / "backend"
    return {
        str(file.relative_to(backend)): hashlib.sha256(file.read_bytes()).hexdigest()
        for folder in API_FOLDERS
        for file in sorted((backend / folder).rglob("*"))
        if file.is_file() and COMPILED not in file.parts
    }


def api(machine: Machine) -> str:
    """As contract(), for the API. The web server and the gateways are not compared."""
    find = ("find", *API_FOLDERS, "-type", "f", "-not", "-path", f"*/{COMPILED}/*")
    said = machine.say(
        "docker", "exec", "-w", "/app", machine.container("api"), *find,
        "-exec", "sha256sum", "{}", "+",
    )  # fmt: skip
    there = {name: value for value, name in (line.split("  ", 1) for line in said.splitlines())}
    here = api_files_here()
    if there != here:
        raise Refused(
            "The API runs other code than this folder has. Nothing was run. Run: bash app.sh up"
        )
    return f"{len(here)} files of {' and '.join(f'backend/{each}' for each in API_FOLDERS)}"


# --- What the run adds ---

COUNTED = (*TABLES, "users", "investigations")
NOT_SETTLED = "alerts that no case has settled"
BLOCKS = "blocks on the ledger"


def amounts(machine: Machine) -> dict[str, int]:
    counts = [f"SELECT '{name}', count(*) FROM {name}" for name in COUNTED]
    counts.append(
        f"SELECT '{NOT_SETTLED}', count(*) FROM suspicious_activities "
        "WHERE investigation_id IS NULL"
    )
    said = dict(line.split("|") for line in machine.sql(" UNION ALL ".join(counts)).splitlines())
    names = (*COUNTED, NOT_SETTLED)
    return {name: int(said[name]) for name in names} | {BLOCKS: max(machine.heights().values())}


# --- The run ---

QUESTION = f"""\
This runs all tests of the project. It takes about 20 minutes. Run nothing else beside it, and use
the application only afterwards.

It uses the running system, and leaves data behind. WHAT IS ON THE LEDGER CAN NEVER BE REMOVED.
- The tests of the contract on the real network add about eight packs, on the ledger only.
- test/app.test.sh adds four users, which it deactivates at the end, and a medicine with four
  batches and ten packs, their shipments, sales, checks, recalls and closed cases. It replaces the
  API container three times, stops a gateway and suspends the distributor for a moment, and opens
  port 5174 to the network for about half a minute.
- The browser tests (test-ui) add medicines and batches named UI-..., with about 20 packs, their
  shipments, sales, checks, recalls, alerts and closed cases.
The results replace the stored ones in results/tests, also if a test fails. Git keeps the old
ones, if they were committed.
Type {WORD} to go on: """


def confirm(read: Callable[[str], str]) -> None:
    try:
        answer = read(QUESTION)
    except EOFError:
        answer = ""
    if answer.strip() != WORD:
        raise Refused("Nothing was run, and nothing was changed.")


def take_passwords() -> dict[str, str]:
    """Out of the environment, so that only the browser tests get them."""
    names = [f"UI_{kind}_{org.upper()}" for kind in ("EMAIL", "PASSWORD") for org in ORGS]
    if missing := [name for name in names if not os.environ.get(name)]:
        raise Refused(f"Not set: {', '.join(missing)}. Run: bash app.sh evidence")
    return {name: os.environ.pop(name) for name in names}


# An email address, a private key and a token. No name of a test has one.
SECRET = re.compile(r"[\w.+-]+@[\w-]+(\.[A-Za-z]{2,})+|PRIVATE KEY|eyJ[\w-]{8,}")


def as_text(stored: dict, passwords: dict[str, str]) -> str:
    text = json.dumps(stored, indent=1, ensure_ascii=False) + "\n"
    if SECRET.search(text) or any(value in text for value in passwords.values()):
        raise Refused("Nothing was stored: the results hold what looks like a secret.")
    return text


def versions(machine: Machine) -> dict[str, str]:
    known = machine.versions()
    return {
        "Docker": known["docker"],
        "Hyperledger Fabric": known["fabric"],
        "PostgreSQL": known["postgresql"],
        "Python": f"{known['python_api']} (API), {platform.python_version()} (its tests)",
        "Node.js": machine.say("node", "--version").lstrip("v"),
        "Playwright": machine.say("frontend/node_modules/.bin/playwright", "--version").split()[-1],
    }


def run(machine: Machine, read: Callable[[str], str], folder: Path, passwords: dict) -> int:
    evidence = tables.read()
    tables.check_names(evidence)
    if unhealthy := machine.unhealthy():
        raise Refused("The system is not ready: " + "; ".join(unhealthy) + ".")
    image, api_files = contract(machine), api(machine)
    confirm(read)
    since, date, before = time.monotonic(), stamp(), amounts(machine)
    commit = machine.say("git", "rev-parse", "HEAD")
    changed = machine.say("git", "status", "--porcelain", "--", ".", ":!results/tests")
    # Only this user can read it.
    with tempfile.TemporaryDirectory(prefix="medishield-evidence-") as temporary:
        running = Running(Path(temporary), passwords)
        with signals(running.stop):
            running.everything(STAGES, SUITES)
    if running.stopped.is_set():
        raise Refused("Stopped, so nothing was stored. What the tests had added stays.")
    seen = worst([each for name in SUITES for each in running.found[name][0]])
    print("  Now the packages and the containers", flush=True)
    after = amounts(machine)
    stored = {
        "format": 1,
        "date": date,
        "minutes": round((time.monotonic() - since) / 60),
        "commit": commit,
        "changed_files": bool(changed),
        "computer": machine.computer(),
        "versions": versions(machine),
        "contract": image,
        "api": api_files,
        "suites": {name: running.found[name][1] for name in SUITES},
        "results": {name: seen[name] for name in evidence.tests if name in seen},
        "added": {name: after[name] - count for name, count in before.items()},
        "audits": audits(),
        "containers": containers(machine),
    }
    text = as_text(stored, passwords)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / tables.RESULTS).write_text(text, encoding="utf-8", newline="\n")
    return report(*tables.write(False, folder))


def report(problems: list[str], audits: list[str]) -> int:
    if problems:
        print("THIS IS NOT COMPLETE EVIDENCE:", *problems, sep="\n  ", file=sys.stderr)
    else:
        print("Every line has its tests, and all of them passed.")
    if audits:
        print("LOOK AT THESE audits of the packages too:", *audits, sep="\n  ")
    return 1 if problems else 0


def main(
    arguments: list[str],
    machine: Machine | None = None,
    read: Callable[[str], str] | None = None,
    folder: Path = tables.FOLDER,
) -> int:
    parser = argparse.ArgumentParser(prog="app.sh evidence", allow_abbrev=False)
    parser.add_argument("--tables", action="store_true", help="make the tables, run nothing")
    parser.add_argument(
        "--check", action="store_true", help="with --tables: compare, write nothing"
    )
    options = parser.parse_args(arguments)
    if options.check and not options.tables:
        parser.error("--check goes with --tables only")
    try:
        if options.tables:
            return report(*tables.write(options.check, folder))
        if read is None:
            if not sys.stdin.isatty():
                raise Refused("This asks before it starts: run it in a terminal. Nothing was run.")
            read = input
        return run(machine or Machine(), read, folder, take_passwords())
    except (Refused, Stop) as reason:
        print(reason, file=sys.stderr)
    except KeyboardInterrupt:
        print("Interrupted. Nothing was stored.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
