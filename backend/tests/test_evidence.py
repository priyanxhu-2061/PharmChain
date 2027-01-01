"""test/evidence.py, which runs all tests and links them to the requirements. Here it starts small
programs in the place of the real suites, and never meets the running system."""

import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import evidence
import evidence_tables as tables
import pytest
from evidence_tables import ROOT, Evidence, Line, NamedTest, Refused

DESIGN = ROOT / "docs/superpowers/specs/2026-12-23-medishield-design.md"
ONE = "backend/tests/test_sales.py: test_a_committed_sale_marks_the_pack_sold"
TWO = "test/app.test.sh: a pharmacy user registering a batch gets 403"


def linked(*names: str, not_tested=()) -> Evidence:
    tests = tuple(tables.one_test(name, "here") for name in names)
    line = Line("F1", "says", "shows" if names else None, tests, not_tested)
    return Evidence((line,), ())


def stored(results: dict, **more) -> dict:
    suite = {"command": "x", "seconds": 1, "passed": 2, "failed": [], "skipped": [],
             "ended_well": True}  # fmt: skip
    return {
        "format": 1, "date": "2026-12-30 20:00 UTC", "minutes": 9, "commit": "0123abc",
        "changed_files": False,
        "computer": {"processor": "P", "processors": 4, "memory_gib": 16.0, "kernel": "6"},
        "versions": {"Docker": "29"}, "suites": {"api": suite}, "results": results,
        "added": {"sales": 3}, "audits": [], "containers": [],
    } | more  # fmt: skip


# --- The real file ---


def test_every_named_test_exists():
    tables.check_names(tables.read())


def test_the_lines_are_the_requirements_and_security_cases_of_the_design():
    design = DESIGN.read_text(encoding="utf-8")
    rows = re.findall(r"^\| ([FN]\d+) \| (.+?) \|", design, re.M)
    cases = re.search(r"^\| Security \| (.+?) \|$", design, re.M)[1].split("; ")
    assert (len(rows), len(cases)) == (16, 7)
    expected = rows + [(f"S{number}", case) for number, case in enumerate(cases, 1)]
    assert [(line.id, line.says) for line in tables.read().lines] == expected


def test_each_security_case_has_a_test_on_the_running_system():
    for line in tables.read().lines:
        if line.id.startswith("S"):
            assert tables.RUNNING in {test.level for test in line.tests}, line.id


def test_the_stored_tables_belong_to_the_stored_results():
    # Not that the run is complete: after a change of the named tests the tables say at the top that
    # it is not, and "evidence --tables --check" fails until the next run.
    tables.write(check=True)


def test_a_test_with_a_level_of_its_own_exists():
    for name in tables.LEVELS:
        assert tables.exists(tables.one_test(name, "LEVELS")), name


def test_a_browser_test_that_invents_answers_has_a_level_that_says_so():
    found = set()
    for file in (ROOT / "frontend/e2e").glob("*.spec.ts"):
        # Each part begins with the title of a test.
        for part in re.split(r"^ *test\(['`]", file.read_text(encoding="utf-8"), flags=re.M)[1:]:
            if re.search(r"\.route\(|\binvent[A-Z]\w*\b", part):
                found.add(f"frontend/e2e/{file.name}: {re.split("['`],", part)[0]}")
    assert len(found) == 3
    assert found == {name for name, level in tables.LEVELS.items() if level == tables.INVENTED}


def test_every_level_is_explained_in_the_tables():
    used = {test.level for test in tables.read().tests.values()}
    assert {level for level in used if f"- **{level}**:" not in tables.INTRO} == set()


@pytest.mark.parametrize(
    ("name", "level"),
    [
        ("backend/tests/test_forest.py: test_matches_scikit_learn", tables.UNIT),
        ("backend/tests/test_measure.py: test_a_short_run_does_exactly_what_it_said",
         tables.PRETENDED),
        ("backend/tests/test_alerts.py: test_each_rule_raises_one_alert", tables.DATABASE),
        ("test/app.test.sh: in both servers, a caller who hangs up counts until the API is done",
         tables.ALONE),
        (TWO, tables.RUNNING),
        (ONE, tables.PRETENDED),
    ],
)  # fmt: skip
def test_the_level_of_a_test(name, level):
    assert tables.one_test(name, "here").level == level


# --- Reading the file ---


def read(tmp_path, text: str) -> Evidence:
    file = tmp_path / "evidence.toml"
    file.write_text(text)
    return tables.read(file)


@pytest.mark.parametrize(
    ("entry", "reason"),
    [
        ("", "names no test"),
        ("tests = []", "names no test"),
        ('not_tested = [{what = "all"}]', "the reason"),
        ('not_tested = [{what = "all", why = " "}]', "the reason"),
        (f'tests = ["{ONE}"]', '"shows"'),
        (f'shows = "x"\ntests = ["{ONE}", "{ONE}"]', "twice"),
        ('shows = "x"\ntests = ["test_sales.py: test_x"]', "known suite"),
        ('shows = "x"\ntests = ["backend/tests/test_sales.py"]', "known suite"),
        (f'shows = "x"\ntest = ["{ONE}"]', "knows only"),
    ],
)
def test_a_line_that_claims_too_much_or_nothing_is_refused(tmp_path, entry, reason):
    with pytest.raises(Refused, match=re.escape(reason)):
        read(tmp_path, f'[[line]]\nid = "F1"\nsays = "x"\n{entry}')


def test_a_line_may_say_why_it_has_no_test(tmp_path):
    found = read(
        tmp_path, '[[line]]\nid = "F1"\nsays = "x"\nnot_tested = [{what = "all", why = "no phone"}]'
    )
    assert tables.line_result(found.lines[0], stored({})) == "not tested here"
    assert tables.problems(found, stored({})) == []


# --- Does a test exist? ---


@pytest.mark.parametrize(
    ("file", "source", "name", "there"),
    [
        ("backend/tests/a.py", "def test_a(x):\n", "test_a", True),
        ("backend/tests/a.py", "def test_ab(x):\n# test_a\n", "test_a", False),
        ("chaincode/test/a.test.ts", "test('a pack\\'s sale', () => {", "a pack's sale", True),
        ("chaincode/test/a.test.ts", "test('a pack is sold', () => {", "a pack", False),
        ("frontend/e2e/a.spec.ts", "test(`${role}: the menu`, x)", "regulator: the menu", True),
        ("frontend/e2e/a.spec.ts", "test(`${role}: the menu`, x)", "regulator: the page", False),
        ("frontend/e2e/a.spec.ts", "`${a}${b}`", "anything at all", False),
        ("test/app.test.sh", 'echo "ok: one is sold"\n', "one is sold", True),
        ("test/app.test.sh", '# echo "ok: one is sold"\n', "one is sold", False),
        ("test/app.test.sh", 'fail "one is sold"\n', "one is sold", False),
    ],
)
def test_a_name_is_looked_up_in_the_source(tmp_path, file, source, name, there):
    assert not tables.exists(NamedTest(file, name), tmp_path)
    (tmp_path / file).parent.mkdir(parents=True)
    (tmp_path / file).write_text(source)
    assert tables.exists(NamedTest(file, name), tmp_path) is there


def test_an_unknown_test_ends_it_and_is_named():
    name = "backend/tests/test_sales.py: test_nobody_wrote_this"
    with pytest.raises(Refused, match="test_nobody_wrote_this"):
        tables.check_names(linked(ONE, name))


# --- The join ---


@pytest.mark.parametrize(
    ("results", "line", "wrong"),
    [
        ({ONE: "passed", TWO: "passed"}, "passed", []),
        ({ONE: "passed", TWO: "failed"}, "failed", [f"F1: failed: {TWO}"]),
        ({ONE: "passed", TWO: "skipped"}, "skipped", [f"F1: skipped: {TWO}"]),
        ({ONE: "passed"}, "did not run", [f"F1: did not run: {TWO}"]),
        ({}, "did not run", [f"F1: did not run: {ONE}", f"F1: did not run: {TWO}"]),
    ],
)
def test_a_line_passes_only_if_all_its_tests_ran_and_passed(results, line, wrong):
    found = linked(ONE, TWO)
    assert tables.line_result(found.lines[0], stored(results)) == line
    assert tables.problems(found, stored(results)) == wrong
    page = tables.page(found, stored(results))
    assert ("This run is not complete evidence" in page) is bool(wrong)
    if wrong:
        assert f"**{line}** |" in page


def test_a_failure_in_no_line_counts_too():
    suite = stored({})["suites"]["api"]
    failed = stored({ONE: "passed"}, suites={"api": suite | {"failed": ["x: y"]}})
    assert tables.problems(linked(ONE), failed) == ["Suite api: 1 failed", "  x: y"]
    ended = stored({ONE: "passed"}, suites={"api": suite | {"ended_well": False}})
    assert tables.problems(linked(ONE), ended) == ["Suite api: ended with an error"]


def test_the_page_shows_level_reason_audit_and_port():
    audit = {"what": "gateway", "tool": "npm audit 10", "date": "D", "packages": 105, "found": []}
    port = {"address": "127.0.0.1", "port": "8000", "inside": "8000/tcp"}
    container = {"name": "api", "running": True, "published": [port], "inside_only": ["1/tcp"]}
    page = tables.page(
        linked(ONE, TWO, not_tested=(("A phone", "none | here"),)),
        stored(
            {ONE: "passed", TWO: "passed"},
            audits=[
                audit | {"not_done": None},
                audit | {"packages": None, "not_done": "no answer"},
                audit | {"not_done": None, "found": [{"package": "left-pad", "what": "high"}]},
            ],
            containers=[container],
        ),
    )
    assert "| F1 | API with a pretended ledger | `backend/tests/test_sales.py` |" in page
    assert "| F1 | running system | `test/app.test.sh` |" in page
    assert "A phone: none \\| here." in page
    assert "| 105 | none known |" in page
    assert "| - | **not done**: no answer |" in page
    assert "**left-pad (high)**" in page
    assert "| api | yes | 127.0.0.1:8000 to 8000/tcp | 1/tcp |" in page


# --- The reports ---


def test_the_worst_result_of_a_name_counts():
    seen = [("a", "passed"), ("a", "skipped"), ("b", "failed"), ("b", "passed"), ("c", "passed")]
    assert evidence.worst(seen) == {"a": "skipped", "b": "failed", "c": "passed"}


def test_the_report_of_pytest(tmp_path):
    report = tmp_path / "r.xml"
    report.write_text(
        '<testsuites><testsuite><testcase classname="tests.test_a" name="test_x[1-2]"/>'
        '<testcase classname="tests.test_a" name="test_x[3]"><failure message="m"/></testcase>'
        '<testcase classname="tests.test_a" name="test_y"><skipped/></testcase>'
        '<testcase classname="tests.test_a" name="test_z"><error/></testcase>'
        '<testcase classname="" name="tests.test_b"><error/></testcase></testsuite></testsuites>'
    )
    a = "backend/tests/test_a.py: "
    assert evidence.from_pytest(report, "backend") == [
        (f"{a}test_x", "passed"), (f"{a}test_x", "failed"), (f"{a}test_y", "skipped"),
        (f"{a}test_z", "failed"), ("backend/tests/test_b.py: tests.test_b", "failed"),
    ]  # fmt: skip


def test_the_report_of_node_test_comes_from_our_reporter(tmp_path):
    # Real tests, run by Node, in the place where the gateway's compiled tests would be.
    file = tmp_path / "a.test.mjs"
    file.write_text(
        "import test from 'node:test';\n"
        "test('good', () => {});\ntest('bad', () => { throw new Error('a secret'); });\n"
        "test.skip('left out', () => {});\ntest.todo('later', () => {});\n"
    )
    report = tmp_path / "r"
    suite = replace(
        evidence.SUITES["gateway"],
        arguments=("node", "--test", str(file)),
        read=lambda place, _: [
            (each["name"], each["result"])
            for each in map(json.loads, place.read_text().splitlines())
            if each["file"] == str(file)
        ],
    )
    running = evidence.Running(tmp_path, {})
    running.suite(suite)
    seen, said = running.found["gateway"]
    assert dict(seen) == {
        "good": "passed", "bad": "failed", "left out": "skipped", "later": "skipped",
    }  # fmt: skip
    assert said["ended_well"] is False
    assert not report.exists()
    # Only names are kept: a message could quote something.
    assert "a secret" not in (tmp_path / "gateway.report").read_text()


def test_a_compiled_test_is_named_by_its_source(tmp_path):
    report = tmp_path / "r"
    line = {"file": f"{ROOT}/gateway/build/test/a.test.js", "name": "x", "result": "passed"}
    report.write_text(json.dumps(line) + "\n")
    assert evidence.from_node(report, "gateway") == [("gateway/test/a.test.ts: x", "passed")]


def test_the_report_of_vitest(tmp_path):
    report = tmp_path / "r"
    each = [{"title": name, "status": name} for name in ("passed", "failed", "pending", "todo")]
    files = [
        {"name": f"{ROOT}/frontend/src/a.test.ts", "status": "failed", "assertionResults": each},
        {"name": f"{ROOT}/frontend/src/b.test.ts", "status": "failed", "assertionResults": []},
    ]
    report.write_text(json.dumps({"testResults": files}))
    a = "frontend/src/a.test.ts: "
    assert evidence.from_vitest(report, "frontend") == [
        (f"{a}passed", "passed"), (f"{a}failed", "failed"), (f"{a}pending", "skipped"),
        (f"{a}todo", "skipped"), ("frontend/src/b.test.ts: (the whole file)", "failed"),
    ]  # fmt: skip


def test_the_report_of_playwright(tmp_path):
    report = tmp_path / "r"
    states = ("expected", "unexpected", "flaky", "skipped")
    specs = [{"file": "a.spec.ts", "title": x, "tests": [{"status": x}]} for x in states]
    report.write_text(json.dumps({"suites": [{"specs": specs[:2], "suites": [
        {"specs": specs[2:]}]}]}))  # fmt: skip
    a = "frontend/e2e/a.spec.ts: "
    assert evidence.from_playwright(report, "frontend/e2e") == [
        (f"{a}expected", "passed"), (f"{a}unexpected", "failed"), (f"{a}flaky", "failed"),
        (f"{a}skipped", "skipped"),
    ]  # fmt: skip


def test_of_the_system_test_the_first_check_without_an_ok_failed_and_the_rest_did_not_run(tmp_path):
    names = tables.system_checks((ROOT / "test/app.test.sh").read_text())
    assert len(names) > 40
    report = tmp_path / "r"

    def seen(count: int) -> list[str]:
        said = [f"ok: {name.replace('*', '12')}\n" for name in names[:count]]
        report.write_text("something else\n" + "".join(said) + "FAIL: x\n")
        return [result for _, result in evidence.from_system(report, "test")]

    assert seen(len(names)) == ["passed"] * len(names)
    assert seen(3) == ["passed"] * 3 + ["failed"]
    assert seen(0) == ["failed"]


# --- Running ---


def suite(name: str, code: str, **more) -> evidence.Suite:
    return evidence.Suite(name, f"run {name}", (sys.executable, "-c", code),
                          lambda place, _: [(name, place.read_text().strip())],
                          "backend", is_output=True, **more)  # fmt: skip


def test_a_suite_that_ends_with_an_error_or_reports_nothing_did_not_end_well(tmp_path, capsys):
    running = evidence.Running(tmp_path, {})
    running.suite(suite("good", "print('passed')"))
    running.suite(suite("bad", "print('passed'); raise SystemExit(3)"))
    running.suite(replace(suite("empty", "print('passed')"), read=lambda *_: []))
    running.suite(replace(suite("lost", ""), is_output=False))
    assert {name: said["ended_well"] for name, (_, said) in running.found.items()} == {
        "good": True, "bad": False, "empty": False, "lost": False,
    }  # fmt: skip
    assert "bad: FAILED" in capsys.readouterr().out


def test_only_the_browser_tests_get_the_passwords(tmp_path, monkeypatch):
    for org in evidence.ORGS:
        monkeypatch.setenv(f"UI_EMAIL_{org.upper()}", "someone")
        monkeypatch.setenv(f"UI_PASSWORD_{org.upper()}", "word")
    running = evidence.Running(tmp_path, evidence.take_passwords())
    code = "import os; print({%d: 'passed'}[sum(name[:3] == 'UI_' for name in os.environ)])"
    running.suite(suite("api", code % 0))
    running.suite(suite("browser", code % 8, needs_passwords=True))
    assert running.found["api"][1]["ended_well"] and running.found["browser"][1]["ended_well"]
    with pytest.raises(Refused, match="UI_PASSWORD_REGULATOR"):
        evidence.take_passwords()


def test_lanes_run_beside_each_other_and_stages_one_after_another(tmp_path):
    mark = "import pathlib,time; p=pathlib.Path({0!r}); (p/{1!r}).touch(); {2}; print('passed')"
    # "a" and "b" each wait until the other has begun.
    wait = "o = p/{0!r}; [time.sleep(.02) for _ in range(500) if not o.exists()]; assert o.exists()"
    place = str(tmp_path)
    suites = {
        "a": suite("a", mark.format(place, "a", wait.format("b"))),
        "b": suite("b", mark.format(place, "b", wait.format("a"))),
        "c": suite("c", mark.format(place, "c", "assert (p/'a').exists() and (p/'b').exists()")),
    }
    running = evidence.Running(tmp_path, {})
    running.everything(((("a",), ("b",)), (("c",),)), suites)
    assert all(said["ended_well"] for _, said in running.found.values())


def test_the_real_stages_hold_every_suite_once_and_the_running_system_alone():
    names = [name for stage in evidence.STAGES for lane in stage for name in lane]
    assert sorted(names) == sorted(evidence.SUITES) == sorted(tables.SUITES)
    for stage in evidence.STAGES:
        if {"network", "system", "browser"} & {name for lane in stage for name in lane}:
            assert len(stage) == len(stage[0]) == 1


def test_a_signal_reaches_a_suite_once_and_its_clean_up_ends(tmp_path):
    code = (
        "import signal,time,pathlib\n"
        f"p = pathlib.Path({str(tmp_path)!r})\n"
        "n = []\n"
        "signal.signal(signal.SIGINT, lambda *_: n.append(1))\n"
        "(p/'ready').touch()\n"
        "while not n: time.sleep(.01)\n"
        "time.sleep(.5)\n"
        "(p/'cleaned').write_text(str(len(n)))\n"
    )
    suites = {"a": suite("a", code), "b": suite("b", "print('passed')")}
    running = evidence.Running(tmp_path, {})

    def twice():
        while not (tmp_path / "ready").exists():
            time.sleep(0.01)
        for _ in range(2):
            os.kill(os.getpid(), signal.SIGINT)
            time.sleep(0.1)

    before = signal.getsignal(signal.SIGINT)
    with evidence.signals(running.stop):
        sender = threading.Thread(target=twice)
        sender.start()
        running.everything(((("a", "b"),),), suites)
        sender.join()
    assert (tmp_path / "cleaned").read_text() == "1"
    assert "b" not in running.found
    assert signal.getsignal(signal.SIGINT) is before


# --- Audits and containers ---


def test_an_audit_without_an_answer_is_not_done(monkeypatch):
    for said in ("", "not json", '{"message": "no way there", "error": {}}', "[]"):
        monkeypatch.setattr(evidence, "output_of", lambda *_, said=said: said)
        for audit in evidence.audits():
            assert audit["not_done"] and audit["packages"] is None
            assert tables.known(audit).startswith("**not done**")


def test_an_audit_names_what_it_found(monkeypatch):
    found = {"vulnerabilities": {"left-pad": {"severity": "high"}},
             "metadata": {"vulnerabilities": {"total": 1}}}  # fmt: skip
    monkeypatch.setattr(evidence, "output_of", lambda *_: json.dumps(found))
    audit = evidence.npm_audit("gateway", "gateway")
    assert (audit["found"], audit["not_done"]) == ([{"package": "left-pad", "what": "high"}], None)
    assert audit["packages"] > 50


def test_the_audit_of_the_api_counts_only_what_was_looked_up(monkeypatch):
    def audit(*packages: dict) -> dict:
        said = json.dumps({"dependencies": packages})
        monkeypatch.setattr(evidence, "output_of", lambda *_: said)
        return evidence.pip_audit()

    good, bad = {"name": "a", "vulns": []}, {"name": "b", "vulns": [{"id": "CVE-1"}, {"id": "P-2"}]}
    found = audit(good, bad)
    assert (found["packages"], found["not_done"]) == (2, None)
    assert found["found"] == [{"package": "b", "what": "CVE-1, P-2"}]
    partly = audit(bad, {"name": "c", "skip_reason": "x"})
    assert "1 of 2" in partly["not_done"]
    # What was found is told, also if not everything was looked at.
    assert "1 of 2" in tables.known(partly) and "**b (CVE-1, P-2)**" in tables.known(partly)
    assert "no package" in audit()["not_done"]


class Machine:
    """What evidence.py asks of Docker, Fabric, PostgreSQL and Git."""

    ill: tuple = ()
    changed = ""
    # What the container of the pharmacy says of its files. The others hold those of this folder.
    pharmacy = "the files"
    # As sha256sum prints the files in the container of the API.
    api = "\n".join(f"{value}  {name}" for name, value in evidence.api_files_here().items())

    def __init__(self) -> None:
        self.asked = 0

    def unhealthy(self):
        return list(self.ill)

    def computer(self):
        return {"processor": "P", "processors": 4, "memory_gib": 16.0, "kernel": "6"}

    def versions(self):
        return {"docker": "29", "fabric": "2.5", "postgresql": "17", "python_api": "3.12"}

    def heights(self):
        self.asked += 1
        return {"regulator": 100 * self.asked}

    def sql(self, statement):
        names = re.findall(r"SELECT '([^']+)'", statement)
        return "\n".join(f"{name}|{self.asked}" for name in names)

    def container(self, service):
        return f"id-of-{service}"

    def say(self, *arguments):
        if arguments[:2] == ("docker", "exec") and "id-of-api" in arguments:
            return self.api
        if "-e" in arguments and "node" in arguments:
            return self.pharmacy if "pharmacy-medishield" in arguments else "the files"
        if arguments[:3] == ("docker", "inspect", "-f"):
            return "medishield-chaincode:0123"
        if arguments[:2] == ("docker", "ps"):
            return "id" if arguments[-1].endswith("medishield-app") else ""
        if arguments[:2] == ("docker", "inspect"):
            ports = {"80/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8000"}], "443/tcp": None}
            settings = {"Ports": ports}
            state = {"Running": True}
            return json.dumps([{"Name": "/api", "State": state, "NetworkSettings": settings}])
        if arguments[:2] == ("git", "status"):
            return self.changed
        return "v1.2.3"


def test_the_containers_show_where_each_port_is_open():
    port = {"address": "127.0.0.1", "port": "8000", "inside": "80/tcp"}
    assert evidence.containers(Machine()) == [
        {"name": "api", "running": True, "published": [port], "inside_only": ["443/tcp"]}
    ]


# --- The whole command ---


@pytest.fixture
def command(tmp_path, monkeypatch):
    """The command with one small suite in the place of all others."""
    for org in evidence.ORGS:
        monkeypatch.setenv(f"UI_EMAIL_{org.upper()}", f"user-of-{org}")
        monkeypatch.setenv(f"UI_PASSWORD_{org.upper()}", f"word-of-{org}")
    monkeypatch.setattr(evidence, "audits", list)
    monkeypatch.setattr(tables, "read", lambda: linked(ONE))
    monkeypatch.setattr(evidence, "STAGES", ((("api",),),))
    folder = tmp_path / "results"

    def start(result="passed", name=ONE, typed="evidence", machine=None):
        one = replace(suite("api", f"print({result!r})"), read=lambda place, _: [
            (name, place.read_text().strip())])  # fmt: skip
        monkeypatch.setattr(evidence, "SUITES", {"api": one})
        code = evidence.main([], machine or Machine(), lambda _: typed, folder)
        file = folder / tables.RESULTS
        return code, json.loads(file.read_text()) if file.exists() else None

    start.folder = folder
    return start


def test_a_good_run_stores_results_and_tables(command, capsys):
    code, found = command()
    assert code == 0
    assert found["results"] == {ONE: "passed"}
    assert found["commit"] == "v1.2.3" and found["changed_files"] is False
    assert found["added"]["sales"] == 1 and found["added"][evidence.BLOCKS] == 100
    assert "all of them passed" in capsys.readouterr().out
    assert evidence.main(["--tables", "--check"], folder=command.folder) == 0
    (command.folder / tables.TABLES).write_text("typed by hand")
    assert evidence.main(["--tables", "--check"], folder=command.folder) == 1
    assert (command.folder / tables.TABLES).read_text() == "typed by hand"
    assert evidence.main(["--tables"], folder=command.folder) == 0


@pytest.mark.parametrize("result", ["failed", "skipped"])
def test_a_bad_run_is_stored_too_and_ends_with_an_error(command, capsys, result):
    code, found = command(result)
    assert (code, found["results"]) == (1, {ONE: result})
    assert f"F1: {result}: {ONE}" in capsys.readouterr().err
    assert "not complete evidence" in (command.folder / tables.TABLES).read_text()
    assert evidence.main(["--tables", "--check"], folder=command.folder) == 1


def test_a_named_test_that_did_not_run_is_an_error(command, capsys):
    code, found = command(name="backend/tests/test_sales.py: another")
    assert (code, found["results"]) == (1, {})
    assert f"F1: did not run: {ONE}" in capsys.readouterr().err


def test_changes_that_are_not_committed_are_told(command):
    machine = Machine()
    machine.changed = " M app.sh"
    assert command(machine=machine)[1]["changed_files"] is True
    assert "changes that were not committed" in (command.folder / tables.TABLES).read_text()


def test_without_the_word_nothing_runs(command, capsys):
    assert command(typed="yes") == (1, None)
    assert "Nothing was run" in capsys.readouterr().err


def test_without_a_healthy_system_nothing_runs(command, capsys):
    machine = Machine()
    machine.ill = ("db is not healthy",)
    assert command(machine=machine) == (1, None)
    assert "db is not healthy" in capsys.readouterr().err


def test_with_another_contract_than_this_folder_has_nothing_runs(command, capsys):
    machine = Machine()
    machine.pharmacy = "other files"
    assert command(machine=machine) == (1, None)
    assert "The contract of pharmacy" in capsys.readouterr().err


@pytest.mark.parametrize("change", ["other", "missing", "more"])
def test_with_another_api_than_this_folder_has_nothing_is_even_asked(
    command, monkeypatch, capsys, change
):
    machine = Machine()
    first, rest = machine.api.split("\n", 1)
    machine.api = {
        "other": f"{'0' * 64}  {first.split()[1]}\n{rest}",
        "missing": rest,
        "more": f"{machine.api}\n{'0' * 64}  app/old.py",
    }[change]
    asked = []
    monkeypatch.setattr(evidence, "confirm", asked.append)
    assert command(machine=machine) == (1, None)
    said = capsys.readouterr().err
    assert asked == [] and "The API runs other code" in said and "bash app.sh up" in said


def test_the_files_of_the_api_are_all_that_the_image_takes_from_the_two_folders():
    here = evidence.api_files_here()
    assert {"app/main.py", "app/detection/model.json", "alembic/env.py"} <= set(here)
    assert not [name for name in here if "__pycache__" in name]
    # The image copies these folders. Another one would have to be compared too.
    copied = re.findall(r"^COPY (?!--from)(.+)$", (ROOT / "backend/Dockerfile").read_text(), re.M)
    assert copied == ["pyproject.toml uv.lock ./", "alembic.ini ./", "alembic alembic", "app app"]


def test_the_tables_say_what_of_the_running_system_was_compared(command):
    command()
    page = (command.folder / tables.TABLES).read_text()
    assert f"| API | {len(evidence.api_files_here())} files of backend/app" in page
    assert "| Web server and gateways | not compared" in page
    assert "| API | not compared" in tables.page(linked(ONE), stored({ONE: "passed"}))


def test_an_audit_that_was_not_done_or_found_something_is_said_at_the_end_and_at_the_top(
    command, monkeypatch, capsys
):
    audit = {"what": "gateway", "tool": "npm audit 10", "date": "D", "packages": 5, "found": [],
             "not_done": None}  # fmt: skip
    found = [{"package": "left-pad", "what": "high"}]
    monkeypatch.setattr(evidence, "audits", lambda: [
        audit,
        audit | {"what": "pages", "packages": None, "not_done": "no answer"},
        audit | {"what": "contract", "found": found},
    ])  # fmt: skip
    # The tests passed, so it is no error.
    assert command()[0] == 0
    said = capsys.readouterr().out
    top = (command.folder / tables.TABLES).read_text().partition("## Requirements")[0]
    for text in (said, top):
        assert "pages (npm audit 10): not done: no answer" in text
        assert "contract (npm audit 10): left-pad (high)" in text
        assert "gateway" not in text.partition("audits")[2]
    # Also when only the tables are made or compared.
    assert evidence.main(["--tables", "--check"], folder=command.folder) == 0
    assert "pages (npm audit 10): not done" in capsys.readouterr().out


def test_audits_without_a_finding_are_not_in_the_way(command, capsys):
    assert command()[0] == 0
    assert "audits" not in capsys.readouterr().out
    assert "audits" not in (command.folder / tables.TABLES).read_text().partition("##")[0]


def test_the_tables_say_which_contract_ran(command):
    assert command()[1]["contract"] == "medishield-chaincode:0123"
    assert (
        "| Contract | medishield-chaincode:0123, " in (command.folder / tables.TABLES).read_text()
    )
    # Of a run from before this was looked at.
    assert "| Contract | not checked" in tables.page(linked(ONE), stored({ONE: "passed"}))


def test_a_test_that_the_command_leaves_out_is_named(command):
    left_out = evidence.SUITES["api"].left_out
    assert left_out == (
        "backend/tests/test_evidence.py: "
        "test_the_stored_tables_belong_to_the_stored_results",
    )  # fmt: skip
    assert tables.exists(tables.one_test(left_out[0], "here"))
    assert "--deselect=tests/test_evidence.py::test_the_stored" in str(evidence.SUITES["api"])
    found = command()[1]
    assert found["suites"]["api"]["left_out"] == []
    found["suites"]["api"]["left_out"] = list(left_out)
    page = tables.page(linked(ONE), found)
    assert f"Left out by this command:\n\n- {left_out[0]}" in page


def test_the_question_says_that_a_bad_run_replaces_a_good_one():
    assert "also if a test fails" in evidence.QUESTION


@pytest.mark.parametrize(
    ("arguments", "code", "said"),
    [(["--help"], 0, "make the tables"), (["--check"], 2, "goes with --tables only")],
)
def test_the_command_line_asks_for_no_password_when_nothing_will_run(arguments, code, said):
    kept = {name: value for name, value in os.environ.items() if not name.startswith("UI_")}
    done = subprocess.run(
        ["bash", ROOT / "app.sh", "evidence", *arguments], env=kept, stdin=subprocess.DEVNULL,
        capture_output=True, text=True,
    )  # fmt: skip
    assert done.returncode == code and said in done.stdout + done.stderr
    assert "PASSWORD" not in done.stderr


def test_without_docker_the_first_message_says_so(without_docker):
    done, asked = without_docker("evidence")
    assert asked and done.returncode == 1
    assert "Docker is not reachable" in done.stderr and "network.sh" not in done.stderr


def test_without_a_terminal_nothing_runs(command, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", open(os.devnull))
    assert evidence.main([], Machine(), None, command.folder) == 1
    assert "terminal" in capsys.readouterr().err


@pytest.mark.parametrize(
    "secret",
    ["word-of-pharmacy", "user-of-regulator", "someone@example.org", "-----BEGIN PRIVATE KEY-----",
     "eyJhbGciOiJFZERTQSJ9"],
)  # fmt: skip
def test_nothing_that_looks_like_a_secret_is_stored(command, capsys, secret):
    machine = Machine()
    machine.computer = lambda: {"processor": secret}
    assert command(machine=machine) == (1, None)
    said = capsys.readouterr()
    assert "Nothing was stored" in said.err and secret not in said.err + said.out


def test_no_name_of_a_linked_test_looks_like_a_secret():
    assert not evidence.SECRET.search((ROOT / "test/evidence.toml").read_text(encoding="utf-8"))
    assert Path(evidence.__file__).parent == ROOT / "test"
