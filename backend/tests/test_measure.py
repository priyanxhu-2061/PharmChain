"""test/measure.py, which measures the running system. Here it never meets that one: its requests go
to this application with a pretended ledger, on a port of its own, and to answers made up here."""

import io
import json
import os
import re
import signal
import subprocess
import threading
import time
from collections import Counter
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from datetime import datetime, timedelta

import httpx
import measure
import measure_tables as tables
import pytest
import uvicorn
from conftest import PASSWORD, SIGN, make_user, refusal
from sqlalchemy import func, select, text
from test_verify import MAKER_KEY, public_pem, signed

from app.models import (
    AuditLog,
    Base,
    BlockchainTransaction,
    MedicineBatch,
    MedicineUnit,
    ScanRecord,
    SuspiciousActivity,
)
from app.services import alerts

# --- Figures ---


def test_the_median_is_the_middle_or_the_mean_of_the_two_in_the_middle():
    assert tables.median([5.0, 1.0, 3.0]) == 3.0
    assert tables.median([4.0, 1.0, 3.0, 2.0]) == 2.5


def test_the_95th_percentile_is_a_measured_time_by_nearest_rank():
    times = [float(n) for n in range(1, 101)]
    assert tables.percentile_95(times[::-1]) == 95.0
    # Rank 0.95 * 30 = 28.5, so the 29th.
    assert tables.percentile_95(times[:30]) == 29.0
    assert tables.percentile_95(times[:20]) == 19.0


def test_fewer_than_twenty_times_have_no_95th_percentile():
    assert tables.percentile_95([1.0] * 19) is None
    assert tables.percentile_95([]) is None


def level(rounds, **more) -> dict:
    return {"part": "sale", "at_once": 4, "size": None, "pack": None, "rounds": rounds} | more


def one_round(times, seconds=1.0, others=None, planned=None, program=0.1, computer=1.0) -> dict:
    others = others or {}
    sent = len(times) + sum(others.values())
    return {
        "planned": sent if planned is None else planned, "sent": sent, "times_ms": times,
        "others": others, "seconds": seconds, "program_processor_seconds": program,
        "computer_processor_seconds": computer,
    }  # fmt: skip


def test_a_level_joins_its_rounds_and_divides_by_the_time_of_all():
    found = tables.summary(
        level(
            [
                one_round([10.0] * 15, 2.0, {"202 PENDING": 1}),
                one_round([30.0] * 15, 4.0, {"202 PENDING": 2, "lost: ReadTimeout": 1}, 25),
            ]
        )
    )
    assert (found.planned, found.sent, found.complete) == (41, 34, 30)
    assert found.others == {"202 PENDING": 3, "lost: ReadTimeout": 1}
    assert (found.median, found.p95, found.smallest, found.largest) == (20.0, 30.0, 10.0, 30.0)
    assert found.per_second == 5.0
    # In processors: seconds of work in a second.
    assert found.program == pytest.approx(0.2 / 6)
    assert found.computer == pytest.approx(2 / 6)


def test_a_level_without_a_complete_answer_has_no_times():
    found = tables.summary(level([one_round([], 1.0, {"503 LEDGER_UNAVAILABLE": 3})]))
    assert (found.complete, found.per_second) == (0, 0.0)
    assert found.median is found.p95 is found.smallest is found.largest is None
    nothing = tables.summary(level([one_round([], 0.0, planned=5)]))
    assert nothing.per_second is None


# --- One round of requests ---


def job(right=lambda status, body: status == 200, done=lambda body: None, **more):
    return measure.Job("/x", {}, right, done, **more)


def run(jobs, answer, at_once=1, stop=None, pace=0.0):
    def connect():
        return httpx.Client(transport=httpx.MockTransport(answer), base_url="http://stand-in")

    return measure.run_round(
        jobs, at_once, connect=connect, send=measure.send, kind_of=measure.kind_of,
        stop=stop or threading.Event(), pace=pace,
    )  # fmt: skip


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        (lambda _: httpx.Response(202, json={"pending": True}), "202"),
        (lambda _: httpx.Response(202, json={"result": "WAITING"}), "202 WAITING"),
        (
            lambda _: httpx.Response(429, json={"code": "TOO_MANY_REQUESTS"}),
            "429 TOO_MANY_REQUESTS",
        ),
        (
            lambda _: httpx.Response(503, json={"code": "LEDGER_UNAVAILABLE"}),
            "503 LEDGER_UNAVAILABLE",
        ),
        (lambda _: httpx.Response(502, text="<html>Bad gateway</html>"), "502"),
        # Whatever is not one of our words could quote what was sent.
        (lambda _: httpx.Response(400, json={"code": "the label eyJ is wrong"}), "400"),
        (lambda _: httpx.Response(400, json=["a", "list"]), "400"),
    ],
)
def test_an_answer_that_is_not_complete_and_right_is_counted_and_is_no_time(answer, kind):
    done = []
    found = run([job(lambda status, body: status == 200, done.append)] * 3, answer)
    assert found.times == []
    assert found.others == {kind: 3}
    assert [each for _, each in found.left] == [kind] * 3
    assert done == []


def test_a_right_status_with_a_wrong_content_is_no_time():
    wrong = job(lambda status, body: status == 200 and body["result"] == "READY")
    found = run([wrong], lambda _: httpx.Response(200, json={"result": "RECALLED"}))
    assert (found.times, found.others) == ([], {"200 RECALLED": 1})
    # Without the field at all.
    found = run([wrong], lambda _: httpx.Response(200, json={}))
    assert (found.times, found.others) == ([], {"200": 1})


def test_a_lost_answer_is_counted_with_its_kind_only():
    def lose(request):
        raise httpx.ReadTimeout("a secret in the message")

    found = run([job()], lose)
    assert (found.times, found.others) == ([], {"lost: ReadTimeout": 1})


def test_a_time_runs_from_sending_to_the_whole_answer():
    class Slow(httpx.SyncByteStream):
        def __iter__(self):
            yield b"{"
            time.sleep(0.05)
            yield b"}"

    found = run([job()] * 2, lambda _: httpx.Response(200, stream=Slow()))
    assert len(found.times) == 2
    assert all(50 <= each < 1000 for each in found.times)
    assert found.seconds >= sum(found.times) / 1000 * 0.99


def test_each_worker_sends_the_next_request_when_its_last_is_answered():
    lock, now, most, sent = threading.Lock(), 0, 0, 0

    def answer(_):
        nonlocal now, most, sent
        with lock:
            now, sent = now + 1, sent + 1
            most = max(most, now)
        time.sleep(0.02)
        with lock:
            now -= 1
        return httpx.Response(200, json={})

    found = run([job() for _ in range(20)], answer, at_once=4)
    assert (most, sent, len(found.times), found.sent) == (4, 20, 20, 20)
    # Five one after another in each of four, not twenty.
    assert 0.1 <= found.seconds < 0.4


def test_a_pace_keeps_the_sendings_apart():
    sent = []

    def answer(_):
        sent.append(time.perf_counter())
        return httpx.Response(200, json={})

    found = run([job()] * 3, answer, pace=0.05)
    assert all(later - earlier >= 0.045 for earlier, later in zip(sent, sent[1:], strict=False))
    # The wait is in no time.
    assert max(found.times) < 45


def test_a_stopped_round_sends_nothing_more_and_keeps_what_it_has():
    stop = threading.Event()

    def answer(_):
        stop.set()
        return httpx.Response(200, json={})

    found = run([job()] * 5, answer, stop=stop)
    assert (found.planned, found.sent, len(found.times)) == (5, 1, 1)


def test_the_work_of_this_program_is_measured():
    def work(_):
        until = time.process_time() + 0.05
        while time.process_time() < until:
            pass
        return httpx.Response(200, json={})

    found = run([job()] * 2, work)
    assert 0.1 <= found.program < 1


def test_the_work_of_the_computer_is_that_between_start_and_end(monkeypatch):
    read = iter([100.0, 103.5])
    monkeypatch.setattr(measure, "computer_seconds", lambda: next(read))
    assert run([job()], lambda _: httpx.Response(200, json={})).computer == 3.5


# --- The plan ---


def test_what_a_complete_run_adds_follows_from_the_table_of_the_plan():
    plan = measure.COMPLETE
    assert plan.register == {1: 10, 10: 10, 50: 10, 100: 10}
    assert plan.ship == {10: 10, 100: 10}
    assert list(plan.writes) == [1, 4, 8, 16]
    assert all(30 <= count <= 100 for count in plan.writes.values())
    assert plan.checks == dict.fromkeys((1, 4, 8, 16, 32), 200)
    assert plan.judge == {1: 200, 50: 200, 500: 200}
    assert plan.rounds == 3
    assert plan.packs == 1 + 10 * (1 + 10 + 50 + 100) == 1611
    assert plan.packs <= 2500


def test_a_short_run_is_small_and_has_every_part():
    plan = measure.SHORT
    assert plan.packs <= 150
    assert all((plan.register, plan.ship, plan.writes, plan.checks, plan.alone, plan.judge))
    assert plan.rounds >= 2


@pytest.mark.parametrize("plan", [measure.COMPLETE, measure.SHORT], ids=lambda plan: plan.kind)
def test_the_plan_has_enough_packs_for_each_part(plan):
    sold = plan.sold
    assert sold == sum(plan.writes.values()) + 1
    # Those that are shipped are there before.
    assert plan.packs >= sum(size * count for size, count in plan.ship.items()) + 1 >= sold
    # Each unused pack is checked once at most.
    assert plan.packs - sold >= sum(plan.checks.values()) + measure.WARM_CHECKS * 2 + plan.alone
    assert sold * plan.checks_of_a_used_pack >= sum(plan.checks.values()) + measure.WARM_CHECKS


def test_the_time_that_is_promised():
    assert measure.COMPLETE.minutes <= 20
    assert measure.SHORT.minutes <= 2


@pytest.mark.parametrize(("total", "rounds"), [(10, 3), (200, 3), (1, 2), (30, 3), (20, 2)])
def test_the_requests_are_spread_over_the_rounds(total, rounds):
    parts = measure.shares(total, rounds)
    assert (sum(parts), len(parts)) == (total, rounds)
    assert max(parts) - min(parts) <= 1


@pytest.mark.parametrize("plan", [measure.COMPLETE, measure.SHORT], ids=lambda plan: plan.kind)
def test_every_round_has_work_for_all_that_send_at_the_same_time(plan):
    for levels in (plan.writes, plan.checks):
        for at_once, count in levels.items():
            assert min(measure.shares(count, plan.rounds)) >= at_once


def test_the_order_changes_from_round_to_round_and_is_always_the_same():
    levels = [1, 4, 8, 16, 32]
    first = [measure.order(levels, "sale", number) for number in range(3)]
    assert first == [measure.order(levels, "sale", number) for number in range(3)]
    assert all(sorted(each) == levels for each in first)
    assert len({tuple(each) for each in first}) == 3


# --- No alert ---


@pytest.mark.parametrize("plan", [measure.COMPLETE, measure.SHORT], ids=lambda plan: plan.kind)
def test_the_planned_checks_raise_no_alert(plan):
    assert measure.planned_alerts(plan) == []


def test_a_plan_that_would_raise_one_is_found():
    # Six scans of one pack in ten minutes.
    many = replace(measure.COMPLETE, writes={1: 30}, checks={1: 200})
    assert many.checks_of_a_used_pack >= 6
    assert "R5" in measure.planned_alerts(many)


def test_a_score_above_the_limit_is_found(monkeypatch):
    trained = alerts.model()
    lower = replace(trained, limit=0.6)
    monkeypatch.setattr(measure.forest, "load", lambda path: lower)
    assert measure.planned_alerts(measure.COMPLETE) == ["SCORE"]


# --- The question, the name, the options ---


@pytest.mark.parametrize("answer", ["", "no", "yes", "Measure", "measure it"])
def test_only_the_word_goes_on(answer):
    with pytest.raises(measure.Stop, match="Nothing was"):
        measure.confirm(measure.SHORT, "PERF-1", "somewhere.json", lambda _: answer)


def test_no_answer_at_all_does_not_go_on():
    def closed(_):
        raise EOFError

    with pytest.raises(measure.Stop):
        measure.confirm(measure.SHORT, "PERF-1", "somewhere.json", closed)


def test_the_question_says_how_much_and_that_it_stays(capsys):
    measure.confirm(measure.COMPLETE, "PERF-1", "somewhere.json", lambda _: " measure ")
    said = capsys.readouterr().out
    plan = measure.COMPLETE
    for number in (plan.packs, plan.transactions, plan.scans):
        assert re.search(rf"\b{number}\b", said)
    assert "PERF-1" in said and "NEVER BE REMOVED" in said and "somewhere.json" in said


@pytest.mark.parametrize(
    "name", ["", "My PC", "a/b", "../x", "x" * 41, "-a", "a-short", "a-incomplete", "a.b", "A"]
)
def test_a_name_that_cannot_be_a_file_or_misleads_is_refused(name):
    with pytest.raises(measure.Stop):
        measure.checked_name(name)


def test_the_name_of_this_computer_in_the_network_is_refused(monkeypatch):
    monkeypatch.setattr(measure.platform, "node", lambda: "Anna-Laptop")
    with pytest.raises(measure.Stop) as refused:
        measure.checked_name("anna-laptop")
    assert "anna" not in str(refused.value).lower()
    assert measure.checked_name("cloud-4cpu") == "cloud-4cpu"


@pytest.mark.parametrize(
    "options", [["--tables", "--short"], ["--check"], ["--tables", "--name", "x"], ["--fast"]]
)
def test_options_that_do_not_belong_together_are_refused(options):
    with pytest.raises(SystemExit) as ended:
        measure.main(options)
    assert ended.value.code == 2


# --- A whole run, against this application ---

ORGS = {
    "regulator": ("RegulatorMSP", "REGULATOR"),
    "manufacturer": ("ManufacturerMSP", "MANUFACTURER"),
    "distributor": ("DistributorMSP", "DISTRIBUTOR"),
    "pharmacy": ("PharmacyMSP", "PHARMACY"),
}


class Contract:
    """The four gateways with one pretended ledger behind them, as far as this program goes."""

    def __init__(self) -> None:
        self.batches, self.units, self.shipments = {}, {}, {}
        self.height = 100
        self.lock = threading.Lock()
        self.seen = Counter()
        # (operation, number of the call) -> what is answered in place of the result. True first
        # does what was asked.
        self.instead = {}
        self.organisations = "APPROVED"

    def __call__(self, call):
        with self.lock:
            self.seen[call.operation] += 1
            special = self.instead.get((call.operation, self.seen[call.operation]))
            if special and not special[0]:
                return special[1](call)
            answer = self.do(call.msp_id, call.operation, call.args)
        return special[1](call) if special else answer

    def do(self, msp_id, operation, args):
        if operation == SIGN:
            made = [
                signed({"b": each["batchNo"], "e": each["expiryDate"], "m": each["medicineCode"],
                        "o": msp_id, "u": each["unitId"], "v": 1})
                for each in args["labels"]
            ]  # fmt: skip
            return httpx.Response(200, json={"signed": made})
        if operation == "GetOrganisation":
            return self.found({"mspId": args["mspId"], "status": self.organisations,
                               "labelPublicKey": public_pem(MAKER_KEY)})  # fmt: skip
        if operation == "GetBatch":
            return self.found(self.batches[args["batchId"]])
        if operation == "VerifyMedicine":
            unit = self.units[args["unitId"]]
            batch = self.batches[unit["batchId"]]
            return self.found(unit | {"expiryDate": batch["expiryDate"], "recallStatus": "NONE"})
        if operation == "RegisterMedicineBatch":
            self.batches[args["batchId"]] = args
        elif operation == "RegisterMedicineUnits":
            for each in args["unitsJson"]:
                self.units[each["unitId"]] = each | {
                    "batchId": args["batchId"], "status": "REGISTERED", "owner": msp_id,
                }  # fmt: skip
        elif operation == "TransferMedicine":
            units = [self.units[each] for each in args["unitIdsJson"]]
            assert all(unit["owner"] == msp_id for unit in units)
            self.shipments[args["shipmentId"]] = (args["toMsp"], units)
        elif operation == "AcceptShipment":
            to, units = self.shipments[args["shipmentId"]]
            assert to == msp_id
            for unit in units:
                unit["owner"] = to
                unit["status"] = "AT_PHARMACY" if to == "PharmacyMSP" else "AT_DISTRIBUTOR"
        else:
            now, then = {"RecordSale": ("AT_PHARMACY", "SOLD"), "RedeemUnit": ("SOLD", "REDEEMED")}[
                operation
            ]
            unit = self.units[args["unitId"]]
            if unit["status"] != now:
                return refusal(409, "INVALID_STATE")(None)
            unit["status"] = then
        self.height += 1
        return httpx.Response(200, json={"result": None, "txId": f"tx-{self.height}"})

    def found(self, result):
        return httpx.Response(200, json={"result": result, "txId": None})


class Machine:
    """What the program asks of Docker, Fabric, PostgreSQL and Git."""

    ill: tuple = ()
    processor = {"processor": "Test processor", "processors": 4, "memory_gib": 16.0, "kernel": "6"}

    def __init__(self, contract, db) -> None:
        self.contract, self.db = contract, db

    def unhealthy(self):
        return list(self.ill)

    def computer(self):
        return dict(self.processor)

    def versions(self):
        return {"docker": "29", "fabric": "2.5", "postgresql": "17", "python_api": "3.12"}

    def commit(self):
        return "0123abc", False

    def heights(self):
        return dict.fromkeys(ORGS, self.contract.height)

    def rows(self):
        self.db.rollback()
        return {
            table: self.db.scalar(text(f"SELECT count(*) FROM {table}")) for table in measure.TABLES
        }

    def outcomes(self):
        self.db.rollback()
        statuses = Counter(self.db.scalars(select(BlockchainTransaction.status)))
        return {each: statuses[each] for each in ("COMMITTED", "PENDING")}

    def not_judged(self, since):
        return 0


@pytest.fixture
def system(live, monkeypatch, tmp_path):
    """The application on a port of its own, and the program told to use that one."""
    app, fake, db = live
    contract = Contract()
    fake.answer = contract
    for org, (msp_id, role) in ORGS.items():
        make_user(db, f"admin@{org}.medishield.example", msp_id, role, is_admin=True)
        monkeypatch.setenv(f"UI_PASSWORD_{org.upper()}", PASSWORD)
        monkeypatch.delenv(f"UI_EMAIL_{org.upper()}", raising=False)
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="error"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    address = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    monkeypatch.setattr(measure, "API", address)
    monkeypatch.setattr(measure, "WEB", address)
    monkeypatch.setattr(measure, "web_certificate", lambda: False)
    monkeypatch.setattr(measure, "FOLDER", tmp_path)
    monkeypatch.setattr(tables, "FOLDER", tmp_path)
    monkeypatch.setattr(measure, "PACE", 0.0)
    machine = Machine(contract, db)
    yield contract, machine, tmp_path
    server.should_exit = True
    thread.join()


@pytest.fixture
def quick(system, monkeypatch):
    """The same without the part that needs a database of its own, which takes seconds to make."""
    monkeypatch.setattr(measure.Run, "judging", lambda self: None)
    return system


def go(machine, *options, answer="measure") -> int:
    return measure.main(["--short", *options], machine=machine, read=lambda _: answer)


def stored(folder) -> dict:
    (file,) = folder.glob("*.json")
    return json.loads(file.read_text())


def by_part(result) -> dict:
    return {
        (each["part"], each["at_once"], each["size"], each["pack"]): tables.summary(each)
        for each in result["levels"]
    }


def test_a_short_run_does_exactly_what_it_said(system, capsys):
    contract, machine, folder = system
    before = machine.rows()
    assert go(machine) == 0
    after = machine.rows()
    plan = measure.SHORT
    assert {name: after[name] - before[name] for name in after} == plan.rows
    assert contract.height == 100 + plan.transactions
    assert [file.name for file in folder.iterdir()] == ["cloud-4cpu-short.json"]

    result = stored(folder)
    assert (result["complete"], result["stopped"], result["kind"]) == (True, None, "short")
    assert result["planned"]["rows"] == plan.rows
    assert result["before"]["rows"] == before and result["after"]["rows"] == after
    assert result["before"]["heights"]["pharmacy"] == 100
    assert result["block"] == {"seconds": 2.0, "transactions": 10}
    assert result["waiting"] == 0
    found = by_part(result)
    assert all(each.complete == each.sent == each.planned for each in found.values())
    for size, count in plan.register.items():
        assert found["register", 1, size, None].complete == count
    for size, count in plan.ship.items():
        assert found["ship", 1, size, None].complete == count
        assert found["accept", 1, size, None].complete == count
    for at_once, count in plan.writes.items():
        assert found["sale", at_once, None, None].complete == count
        assert found["use", at_once, None, None].complete == count
    for at_once, count in plan.checks.items():
        for pack in ("unused", "used"):
            assert found["check", at_once, None, pack].complete == count
    assert found["alone", 1, None, "unused"].complete == plan.alone
    for size, count in plan.judge.items():
        assert found["judge", 1, size, None].complete == count
    # Every part and nothing else.
    assert len(found) == len(result["levels"])


def test_a_run_raises_no_alert_and_names_everything_perf(quick):
    _, machine, folder = quick
    assert go(machine) == 0
    db = machine.db
    db.rollback()
    assert db.scalar(select(func.count()).select_from(SuspiciousActivity)) == 0
    assert stored(folder)["alerts"] == {"before": 0, "after": 0, "of_this_run": 0}
    assert all(each.startswith("PERF-") for each in db.scalars(select(MedicineBatch.batch_no)))
    assert set(db.scalars(select(BlockchainTransaction.status))) == {"COMMITTED"}
    # Each pack has a buyer of its own.
    of_one_device = select(func.count(ScanRecord.unit_id.distinct())).group_by(
        ScanRecord.device_hash
    )
    assert set(db.scalars(of_one_device)) == {1}


def test_new_alerts_are_reported(quick, monkeypatch, capsys):
    _, machine, folder = quick
    trained = alerts.model()
    # The application is stricter here than the plan expects.
    monkeypatch.setattr(alerts, "model", lambda: replace(trained, limit=0.55))
    assert go(machine) == 0
    found = stored(folder)["alerts"]
    assert found["before"] == 0 and found["after"] == found["of_this_run"] > 0
    assert f"{found['of_this_run']} new" in capsys.readouterr().out
    assert "alert" in tables.make([stored(folder)]).lower()


def test_no_changes_nothing(quick, capsys):
    contract, machine, folder = quick
    before = machine.rows()
    assert go(machine, answer="no") == 1
    assert machine.rows() == before
    assert (contract.height, list(folder.iterdir())) == (100, [])
    assert not contract.seen
    assert "Nothing was" in capsys.readouterr().err


def test_a_system_that_is_not_healthy_is_not_even_asked_about(quick, capsys):
    contract, machine, folder = quick
    machine.ill = ("gateway-pharmacy is not healthy",)

    def never(_):
        raise AssertionError("asked")

    before = machine.rows()
    assert measure.main(["--short"], machine=machine, read=never) == 1
    assert machine.rows() == before and list(folder.iterdir()) == []
    assert "gateway-pharmacy" in capsys.readouterr().err


def test_an_api_that_does_not_answer_stops_before_the_question(quick, monkeypatch, capsys):
    _, machine, folder = quick
    monkeypatch.setattr(measure, "API", "http://127.0.0.1:9")
    assert go(machine) == 1
    assert list(folder.iterdir()) == []


def test_a_wrong_password_stops_before_anything_is_written(quick, monkeypatch, capsys):
    contract, machine, folder = quick
    monkeypatch.setenv("UI_PASSWORD_PHARMACY", "wrong-horse")
    before = machine.rows()
    assert go(machine) == 1
    assert machine.rows() == before and contract.height == 100
    said = capsys.readouterr()
    assert "wrong-horse" not in said.out + said.err
    assert "pharmacy" in said.err


def test_an_organisation_that_is_not_approved_stops_before_anything_is_written(quick, capsys):
    contract, machine, folder = quick
    contract.organisations = "SUSPENDED"
    before = machine.rows()
    assert go(machine) == 1
    assert machine.rows() == before and contract.height == 100
    assert "approved" in capsys.readouterr().err


def test_a_check_that_was_not_stored_is_no_complete_answer():
    run_ = measure.Run(measure.SHORT, {}, {"levels": []}, None)
    run_.name = "PERF-1"
    pack = measure.MeasuredPack("U", "L", "C", "D")
    answers = (
        (run_.use(pack), {"result": "PASSED"}),
        (run_.check(pack), {"result": "READY", "pack": {"batchNo": "PERF-1"}}),
    )
    for job_, body in answers:
        assert measure.kind_of(job_, httpx.Response(200, json=body | {"reference": "R"})) is None
        assert measure.kind_of(job_, httpx.Response(200, json=body | {"reference": None}))


def test_a_used_pack_is_not_checked_more_often_than_was_looked_at():
    run_ = measure.Run(measure.SHORT, {}, {"levels": []}, None)
    run_.used = [measure.MeasuredPack("U", "L", "C", "D") for _ in range(3)]
    most = measure.SHORT.checks_of_a_used_pack
    assert len(run_.next_used(1000)) == 3 * most
    assert [each.checks for each in run_.used] == [most] * 3


def test_a_request_that_is_not_counted_renews_the_session_too(monkeypatch):
    renewed = []
    monkeypatch.setattr(measure.Staff, "fresh", lambda self: renewed.append(self.org))
    monkeypatch.setattr(measure, "connected", lambda base: nullcontext(None))
    monkeypatch.setattr(measure, "send", lambda client, job_: httpx.Response(200, json={}))
    run_ = measure.Run(measure.SHORT, {}, {"levels": []}, None)
    run_.must(job(staff=measure.Staff("pharmacy", "e", "p")), "This")
    assert renewed == ["pharmacy"]


def test_writes_that_wait_or_are_refused_are_counted_and_their_packs_left_alone(quick, monkeypatch):
    contract, machine, folder = quick
    # One level of so many writes that these few are results and do not end the run.
    monkeypatch.setattr(measure, "SHORT", replace(measure.SHORT, writes={4: 40}))
    unknown = refusal(504, "COMMIT_UNKNOWN", txId="tx-unknown")
    # Counted from the start, warm-ups included.
    contract.instead = {
        ("RecordSale", 3): (True, unknown),
        ("RecordSale", 5): (False, refusal(503, "LEDGER_UNAVAILABLE")),
        ("RedeemUnit", 4): (True, unknown),
    }
    assert go(machine) == 0
    result = stored(folder)
    others = Counter()
    for each in by_part(result).values():
        others.update(each.others)
    assert others == {"202": 1, "503 LEDGER_UNAVAILABLE": 1, "202 WAITING": 1}
    found = by_part(result)
    sales = [found["sale", at_once, None, None] for at_once in measure.SHORT.writes]
    assert sum(each.complete for each in sales) == sum(measure.SHORT.writes.values()) - 2
    # Two packs were never sold for sure, so nobody uses them.
    uses = [found["use", at_once, None, None] for at_once in measure.SHORT.writes]
    assert sum(each.sent for each in uses) == sum(measure.SHORT.writes.values()) - 2
    # The refused sale is settled.
    assert result["waiting"] == 2
    assert result["alerts"]["of_this_run"] == 0


def test_a_lost_registration_leaves_its_packs_alone(quick, monkeypatch):
    contract, machine, folder = quick
    monkeypatch.setattr(measure, "SHORT", replace(measure.SHORT, register={10: 20}))
    unknown = refusal(504, "COMMIT_UNKNOWN", txId="tx-unknown")
    contract.instead = {("RegisterMedicineUnits", 2): (True, unknown)}
    assert go(machine) == 0
    result = stored(folder)
    machine.db.rollback()
    pending = select(MedicineUnit.id).where(MedicineUnit.pending_tx_id.is_not(None))
    waiting = machine.db.scalars(pending).all()
    checked = machine.db.scalars(select(ScanRecord.unit_id)).all()
    assert waiting and not set(waiting) & set(checked)
    assert result["waiting"] == 1


def test_an_interrupted_run_keeps_what_it_has(quick, monkeypatch, capsys):
    contract, machine, folder = quick
    ordinary = measure.Run.measure

    def interrupted(self, level, jobs, **more):
        if level["part"] == "sale":
            self.stop.set()
        return ordinary(self, level, jobs, **more)

    monkeypatch.setattr(measure.Run, "measure", interrupted)
    assert go(machine) == 1
    (file,) = folder.iterdir()
    assert re.fullmatch(r"cloud-4cpu-short-incomplete-\d{8}-\d{6}\.json", file.name)
    result = stored(folder)
    assert result["complete"] is False and "interrupted" in result["stopped"]
    parts = {each["part"] for each in result["levels"] if tables.summary(each).complete}
    assert {"register", "ship", "accept"} <= parts and "use" not in parts
    assert result["after"]["rows"]["medicine_units"] == measure.SHORT.packs
    assert "INCOMPLETE" in tables.make([result])


def test_an_unforeseen_fault_keeps_what_it_has_and_quotes_nothing(quick, monkeypatch, capsys):
    _, machine, folder = quick

    def broken(self):
        raise ValueError("a scratch code ABCDE-FGHJK")

    monkeypatch.setattr(measure.Run, "uses", broken)
    assert go(machine) == 1
    said = capsys.readouterr()
    assert "ABCDE" not in said.out + said.err + json.dumps(stored(folder))
    assert "ValueError" in stored(folder)["stopped"]


def test_a_complete_result_is_not_replaced_by_an_incomplete_one(quick, monkeypatch):
    _, machine, folder = quick
    assert go(machine) == 0
    whole = (folder / "cloud-4cpu-short.json").read_bytes()
    monkeypatch.setattr(measure.Run, "uses", lambda self: 1 / 0)
    assert go(machine) == 1
    assert (folder / "cloud-4cpu-short.json").read_bytes() == whole
    assert len(list(folder.iterdir())) == 2


def test_another_computer_needs_another_name(quick, capsys):
    contract, machine, folder = quick
    assert go(machine) == 0
    height = contract.height
    machine.processor = machine.processor | {"processors": 8}
    assert go(machine) == 1
    assert contract.height == height
    assert "--name" in capsys.readouterr().err
    assert go(machine, "--name", "laptop") == 0
    assert (folder / "laptop-short.json").is_file()


def test_no_secret_is_printed_or_stored(system, capsys, monkeypatch):
    contract, machine, folder = system
    secrets = {PASSWORD}
    ordinary = httpx.Client.send

    def watched(self, request, **more):
        response = ordinary(self, request, **more)
        response.read()
        secrets.update(re.findall(r"medishield_session=([^;\s]+)", str(response.headers)))
        for text_ in (request.content.decode(), response.text):
            for name in ("csrfToken", "scratchCode", "code", "label", "device", "qrText"):
                secrets.update(re.findall(rf'"{name}":\s*"([^"]+)"', text_))
            secrets.update(re.findall(r'"unitCode":\s*"([^"]+)"', text_))
        return response

    monkeypatch.setattr(httpx.Client, "send", watched)
    assert go(machine) == 0
    # The code of the medicine is no secret.
    secrets = {each for each in secrets if not each.startswith("PERF-")}
    assert len(secrets) > 3 * measure.SHORT.sold
    said = capsys.readouterr()
    everything = said.out + said.err + "".join(file.read_text() for file in folder.iterdir())
    everything += tables.make([stored(folder)])
    assert [each for each in secrets if each in everything] == []
    assert "medishield.example" not in everything
    assert measure.platform.node() not in everything
    assert str(measure.ROOT) not in everything


def test_a_session_is_renewed_before_it_ends_and_logins_are_few(quick, monkeypatch):
    _, machine, folder = quick
    logins = []
    ordinary = measure.Staff.log_in
    monkeypatch.setattr(
        measure.Staff, "log_in", lambda self: (logins.append(self.org), ordinary(self))[1]
    )
    assert go(machine) == 0
    assert sorted(logins) == sorted(ORGS)
    staff = measure.Staff("pharmacy", "admin@pharmacy.medishield.example", PASSWORD)
    staff.log_in()
    assert PASSWORD not in repr(staff) and staff.headers["Cookie"] not in repr(staff)
    logins.clear()
    staff.fresh()
    assert logins == []
    staff.since -= measure.SESSION_SECONDS
    staff.fresh()
    assert logins == ["pharmacy"]


def test_the_judging_is_done_in_a_database_of_its_own(engine, monkeypatch):
    with measure.judging_database([1, 50]) as judge:
        assert "medishield_measure" in str(judge.session.get_bind().url)
        for checks in (1, 50):
            pack = judge.packs[checks]
            assert (
                judge.session.scalar(
                    select(func.count()).select_from(ScanRecord).where(ScanRecord.unit_id == pack)
                )
                == checks
            )
            assert judge.judge(checks) is None
        # The application's function never raises. What it logs must not count as a time.
        monkeypatch.setattr(alerts, "judge_pack", lambda *args: 1 / 0)
        assert judge.judge(1) == "not judged"
    with engine.connect() as connection:
        names = connection.execute(text("SELECT datname FROM pg_database")).scalars().all()
        assert "medishield_measure" not in names
        assert connection.scalar(select(func.count()).select_from(AuditLog)) == 0


def test_every_table_that_a_run_adds_to_is_counted():
    known = {table.name for table in Base.metadata.sorted_tables}
    assert set(measure.TABLES) == set(measure.SHORT.rows) <= known


# --- Facts about the computer ---


def test_the_block_settings_come_from_the_file_of_the_network():
    assert measure.block_settings() == {"seconds": 2.0, "transactions": 10}


def test_the_work_of_the_computer_leaves_out_what_is_idle(monkeypatch):
    line = "cpu  100 10 50 1000 200 5 5 77 0 0\ncpu0 1 1 1 1\n"
    monkeypatch.setattr(measure, "open", lambda *_: io.StringIO(line), raising=False)
    ticks = measure.os.sysconf("SC_CLK_TCK")
    assert measure.computer_seconds() == pytest.approx(170 / ticks)


# --- The tables ---


def a_result(**more) -> dict:
    return {
        "format": 1, "name": "cloud-4cpu", "kind": "complete", "complete": True, "stopped": None,
        "date": "2026-12-30 18:00 UTC", "commit": "0123abc", "changed_files": False,
        "minutes": 11.5,
        "computer": {"processor": "P", "processors": 4, "memory_gib": 15.7, "kernel": "6.1"},
        "versions": {"docker": "29", "fabric": "2.5.17", "postgresql": "17.12",
                     "python_api": "3.12.16", "python_program": "3.12.1"},
        "block": {"seconds": 2.0, "transactions": 10}, "load_before": 0.1,
        "planned": {"packs": 1, "transactions": 3, "rows": {"sales": 1}},
        "before": {"heights": {"regulator": 100}, "rows": {"sales": 5, "medicine_units": 7},
                   "transactions": {"COMMITTED": 50, "PENDING": 0}},
        "after": {"heights": {"regulator": 103}, "rows": {"sales": 6, "medicine_units": 8},
                  "transactions": {"COMMITTED": 53, "PENDING": 0}},
        "alerts": {"before": 82, "after": 82, "of_this_run": 0},
        "waiting": 0, "not_judged": 0,
        "levels": [level([one_round([2100.0] * 30, 63.0, {"202": 2})])],
    } | more  # fmt: skip


def test_every_heading_names_the_computer_the_date_and_the_one_computer():
    text_ = tables.make([a_result(), a_result(name="laptop", date="2027-01-05 09:00 UTC")])
    headings = [line for line in text_.splitlines() if line.startswith("##")]
    assert len(headings) >= 4
    for line in headings:
        assert "four organisations on one computer" in line
        assert ("cloud-4cpu" in line and "2026-12-30" in line) or (
            "laptop" in line and "2027-01-05" in line
        )


def test_a_table_shows_the_figures_and_the_other_answers():
    text_ = tables.make([a_result()])
    (row,) = [line for line in text_.splitlines() if line.startswith("| 4 |")]
    assert [cell.strip() for cell in row.strip("|").split("|")] == [
        "4", "30", "2100", "2100", "2100", "2100", "0.48", "0.00", "0.02", "202: 2",
    ]  # fmt: skip
    few = a_result(levels=[level([one_round([2100.0] * 19, 63.0)])])
    (row,) = [line for line in tables.make([few]).splitlines() if line.startswith("| 4 |")]
    assert row.split("|")[4].strip() == "too few"
    short = a_result(levels=[level([one_round([2100.0] * 19, 63.0, planned=25)])])
    (row,) = [line for line in tables.make([short]).splitlines() if line.startswith("| 4 |")]
    assert row.split("|")[10].strip() == "not sent: 6"


def test_every_heading_of_an_incomplete_run_says_so():
    made = tables.make([a_result(complete=False, stopped="interrupted")])
    headings = [line for line in made.splitlines() if line.startswith("##")]
    assert headings and all("INCOMPLETE" in line for line in headings)


def test_the_tables_say_what_a_reader_must_know():
    text_ = " ".join(tables.make([a_result()]).split())
    assert "waits up to 2 s for its block" in text_
    assert "without the web server's limit" in text_
    assert "closed loop" in text_
    assert "nearest rank" in text_
    assert "never be removed" in text_


def test_a_level_in_which_this_program_was_busy_is_named():
    busy = a_result(levels=[level([one_round([20.0] * 30, 1.0, program=0.9)])])
    assert "may have been the limit" in tables.make([busy])
    assert "may have been the limit" not in tables.make([a_result()])


def test_tables_are_written_and_checked_without_any_request(tmp_path, monkeypatch, capsys):
    def never(*args, **more):
        raise AssertionError("a request or a command")

    monkeypatch.setattr(httpx.Client, "send", never)
    monkeypatch.setattr(subprocess, "run", never)
    monkeypatch.setattr(tables, "FOLDER", tmp_path)
    assert measure.main(["--tables"]) == 1  # nothing measured yet
    (tmp_path / "cloud-4cpu.json").write_text(json.dumps(a_result()))
    assert measure.main(["--tables", "--check"]) == 1
    assert not (tmp_path / "tables.md").exists()
    assert measure.main(["--tables"]) == 0
    assert measure.main(["--tables", "--check"]) == 0
    (tmp_path / "laptop.json").write_text(json.dumps(a_result(name="laptop")))
    assert measure.main(["--tables", "--check"]) == 1
    assert measure.main(["--tables"]) == 0
    assert "laptop" in (tmp_path / "tables.md").read_text()


def test_the_stored_tables_belong_to_the_stored_results():
    if not list(tables.FOLDER.glob("*.json")):
        pytest.skip("nothing was measured yet")
    tables.write(check=True)


@pytest.mark.parametrize(
    ("options", "code", "said"),
    [
        (["--help"], 0, "a trial of about"),
        (["-h"], 0, "a trial of about"),
        (["--shrt"], 2, "unrecognized arguments"),
        (["--name"], 2, "expected one argument"),
        (["--name", "x", "--check"], 2, "--tables goes with --check only"),
        # Only these need the system.
        (["--short", "--name", "x"], 1, "Docker is not reachable"),
        ([], 1, "Docker is not reachable"),
    ],
)
def test_docker_is_asked_only_for_a_measurement(without_docker, options, code, said):
    done, asked = without_docker("measure", *options)
    assert done.returncode == code and said in done.stdout + done.stderr
    assert asked is (code == 1)


def test_the_planned_ages_cover_the_longest_run():
    # A pack is used at most this long after its sale, so the plan must have looked that far.
    assert max(measure.AGES) >= measure.LONGEST_SECONDS + 600


@contextmanager
def later(monkeypatch, seconds):
    monotonic, clock = time.monotonic, measure.clock
    monkeypatch.setattr(measure.time, "monotonic", lambda: monotonic() + seconds)
    monkeypatch.setattr(measure, "clock", lambda: clock() + seconds)
    yield


def test_a_run_that_takes_too_long_is_stopped(quick, monkeypatch):
    _, machine, folder = quick
    ordinary = measure.Run.uses

    def slow(self):
        with later(monkeypatch, measure.LONGEST_SECONDS):
            ordinary(self)

    monkeypatch.setattr(measure.Run, "uses", slow)
    assert go(machine) == 1
    assert "too long" in stored(folder)["stopped"]


def test_the_date_is_in_utc():
    assert datetime.strptime(measure.stamp(), "%Y%m%d-%H%M%S") - datetime.now(measure.UTC).replace(
        tzinfo=None
    ) < timedelta(seconds=2)


def test_the_first_signal_ends_a_run_in_order_and_a_late_second_one_at_once(monkeypatch, capsys):
    stop = threading.Event()
    with measure.signals(stop) as keys, keys.at_once():
        os.kill(os.getpid(), signal.SIGINT)
        os.kill(os.getpid(), signal.SIGINT)  # the same key press, passed on twice
        assert stop.is_set()
        with later(monkeypatch, 3), pytest.raises(KeyboardInterrupt):
            os.kill(os.getpid(), signal.SIGINT)
            time.sleep(1)
    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler


def test_a_late_second_key_press_that_arrives_twice_cuts_the_last_readings_only_once(monkeypatch):
    with measure.signals(threading.Event()) as keys:
        with keys.at_once():
            os.kill(os.getpid(), signal.SIGINT)
        with later(monkeypatch, 3):
            with keys.at_once(), pytest.raises(KeyboardInterrupt):
                os.kill(os.getpid(), signal.SIGINT)
                time.sleep(1)
            with keys.at_once():  # the last readings
                os.kill(os.getpid(), signal.SIGINT)  # the same press, passed on by uv
                time.sleep(0.01)


def test_a_command_that_fails_quotes_nothing():
    with pytest.raises(measure.Stop) as failed:
        measure.Machine().say("bash", "-c", "echo a-secret; echo a-secret >&2; exit 1")
    assert "a-secret" not in str(failed.value)


def test_the_readme_has_the_numbers_of_the_plans():
    readme = (measure.ROOT / "README.md").read_text()
    for plan, first in ((measure.SHORT, "`--short`, a trial"), (measure.COMPLETE, "complete")):
        numbers = f"| {first} | {plan.packs} | {plan.transactions} | {plan.scans} |"
        assert f"{numbers} about {plan.minutes:.0f} minutes |" in readme


# --- A run that lost something ---


def test_a_run_that_loses_the_api_is_stopped_and_an_earlier_result_stays(
    quick, monkeypatch, capsys
):
    contract, machine, folder = quick
    assert go(machine) == 0
    good = (folder / "cloud-4cpu-short.json").read_bytes()
    capsys.readouterr()
    ordinary = measure.Run.measure

    def losing(self, level, jobs, **more):
        if level["part"] == "check":
            monkeypatch.setattr(measure, "API", "http://127.0.0.1:9")
        return ordinary(self, level, jobs, **more)

    monkeypatch.setattr(measure.Run, "measure", losing)
    assert go(machine) == 1
    assert (folder / "cloud-4cpu-short.json").read_bytes() == good
    (file,) = folder.glob("*-incomplete-*.json")
    result = json.loads(file.read_text())
    assert result["complete"] is False
    assert "the system was lost" in result["stopped"] and "check" in result["stopped"]
    # It stopped after the first round, and did not go through all the others.
    checks = [each for each in result["levels"] if each["part"] == "check"]
    assert sum(len(each["rounds"]) for each in checks) == 1
    assert "INCOMPLETE" in capsys.readouterr().out


def a_run(tmp_path) -> measure.Run:
    return measure.Run(measure.SHORT, {}, {"levels": []}, tmp_path / "run.json")


@pytest.mark.parametrize(
    ("others", "said"),
    [
        ({"202 PENDING": 5}, None),
        ({"429": 4, "503 LEDGER_UNAVAILABLE": 5}, None),
        ({"lost: ReadTimeout": measure.MOST_LOST}, None),
        ({"lost: ReadTimeout": measure.MOST_LOST, "lost: ConnectError": 1}, "the system was lost"),
        ({"401 NOT_AUTHENTICATED": 1}, "the session was lost"),
        ({"401": 1}, "the session was lost"),
        # Answers that came are no lost system.
        ({"503 LEDGER_UNAVAILABLE": 10}, "no complete answer (503 LEDGER_UNAVAILABLE: 10) at"),
        ({"202 PENDING": 9, "429": 1}, "no complete answer (202 PENDING: 9, 429: 1) at"),
    ],
)
def test_a_round_that_shows_a_lost_system_or_session_ends_the_run(tmp_path, others, said):
    run_ = a_run(tmp_path)
    (level_,) = run_.levels("sale")
    kinds = list(Counter(others).elements())
    kinds += [None] * (10 - len(kinds))

    def measured():
        run_.measure(
            level_, kinds, planned=10, connect=nullcontext, send=lambda _, kind: kind,
            kind_of=lambda kind, _: kind,
        )  # fmt: skip

    if said is None:
        measured()
    else:
        with pytest.raises(measure.Stop, match=f"^{re.escape(said)}"):
            measured()
    # Kept in both cases.
    assert json.loads(run_.file.read_text())["levels"][0]["rounds"][0]["sent"] == 10


def test_a_complete_run_has_the_stated_share_at_every_level(tmp_path):
    run_ = a_run(tmp_path)
    good = measure.LEAST_PERCENT
    run_.result["levels"] = [
        level([one_round([1.0] * good, others={"202": 100 - good})]),
        level([one_round([1.0] * 100)], part="use"),
    ]
    assert run_.too_few() is None
    run_.result["levels"][1] = level([one_round([1.0] * (good - 1), planned=100)], part="use")
    said = run_.too_few()
    assert f"{good} %" in said and f"use, 4 at the same time ({good - 1} of 100)" in said
    assert "sale" not in said


def test_a_run_with_too_few_answers_is_incomplete(quick, monkeypatch):
    _, machine, folder = quick
    monkeypatch.setattr(measure.Run, "too_few", lambda self: "too few answers")
    assert go(machine) == 1
    (file,) = folder.iterdir()
    assert "-incomplete-" in file.name
    assert stored(folder)["stopped"] == "too few answers"


@pytest.mark.parametrize(
    ("reading", "answer"),
    [
        ("heights", None), ("heights", {"regulator": 1}), ("rows", None), ("outcomes", None),
        ("not_judged", None),
    ],
)  # fmt: skip
def test_a_run_whose_end_could_not_be_read_is_incomplete(quick, monkeypatch, reading, answer):
    _, machine, folder = quick
    ordinary, finished = getattr(machine, reading), []
    monkeypatch.setattr(measure.Run, "judging", lambda self: finished.append(True))

    def read(*args):
        if not finished:
            return ordinary(*args)
        if answer is None:
            raise measure.Stop("a command failed")
        return answer

    monkeypatch.setattr(machine, reading, read, raising=False)
    assert go(machine) == 1
    result = stored(folder)
    assert result["complete"] is False and "could not be read at the end" in result["stopped"]


def test_alerts_that_cannot_be_read_at_the_end_make_a_run_incomplete(quick, monkeypatch):
    _, machine, folder = quick
    monkeypatch.setattr(
        measure.Run,
        "judging",
        lambda self: monkeypatch.setattr(measure, "API", "http://127.0.0.1:9"),
    )
    assert go(machine) == 1
    assert "the open alerts" in stored(folder)["stopped"]


# --- Interrupted at the end ---


def press() -> None:
    os.kill(os.getpid(), signal.SIGINT)
    time.sleep(0.01)


def test_a_second_interruption_during_the_last_readings_still_saves_and_reports(
    quick, monkeypatch, capsys
):
    _, machine, folder = quick
    ordinary, heights = measure.Run.measure, machine.heights
    stopped = []

    def first(self, level, jobs, **more):
        if level["part"] == "sale" and not stopped:
            stopped.append(True)
            press()
        return ordinary(self, level, jobs, **more)

    def second():
        if stopped:
            monkeypatch.setattr(measure.time, "monotonic", lambda: time.perf_counter() + 10**9)
            press()
        return heights()

    monkeypatch.setattr(measure.Run, "measure", first)
    monkeypatch.setattr(machine, "heights", second, raising=False)
    assert go(machine) == 1
    said = capsys.readouterr()
    assert "Nothing was" not in said.out + said.err and "before anything" not in said.err
    assert "could not be read" in said.out and "reconcile" in said.out
    assert f"Planned were {measure.SHORT.packs} packs" in said.out
    result = stored(folder)
    assert result["stopped"].startswith("interrupted;")
    assert "interrupted during the last readings" in result["stopped"]


def test_an_interruption_during_the_report_does_not_cut_it(quick, monkeypatch, capsys):
    _, machine, folder = quick
    ordinary = measure.report

    def pressed(result, file):
        press()
        monkeypatch.setattr(measure.time, "monotonic", lambda: time.perf_counter() + 10**9)
        press()
        ordinary(result, file)

    monkeypatch.setattr(measure, "report", pressed)
    assert go(machine) == 0
    said = capsys.readouterr()
    assert "Added for ever" in said.out and "before anything" not in said.err


@pytest.mark.parametrize("fault", [KeyboardInterrupt, OSError])
def test_a_fault_after_the_start_never_says_that_nothing_was_written(
    quick, monkeypatch, capsys, fault
):
    _, machine, folder = quick

    def broken(result, file):
        raise fault("a scratch code ABCDE")

    monkeypatch.setattr(measure, "report", broken)
    assert go(machine) == 1
    said = capsys.readouterr().err
    assert "othing was" not in said and "before anything" not in said and "ABCDE" not in said
    assert re.search(r"PERF-\d{8}-\d{6}", said) and "for ever" in said


def test_a_fault_before_the_start_says_that_nothing_was_written(quick, monkeypatch, capsys):
    _, machine, folder = quick

    def broken():
        raise KeyboardInterrupt

    monkeypatch.setattr(machine, "computer", broken, raising=False)
    assert go(machine) == 1
    assert "before anything was written" in capsys.readouterr().err


# --- What was really added ---


def test_the_report_says_what_was_really_added(quick, monkeypatch, capsys):
    contract, machine, folder = quick
    # Of 100 packs in one request, or of fewer: the first that is counted.
    contract.instead = {
        ("RegisterMedicineUnits", 2): (False, refusal(503, "LEDGER_UNAVAILABLE")),
    }
    before = machine.rows()["medicine_units"]
    assert go(machine) == 1
    packs = machine.rows()["medicine_units"] - before
    assert packs < measure.SHORT.packs
    result = stored(folder)
    committed = [result[each]["transactions"]["COMMITTED"] for each in ("before", "after")]
    assert committed[1] - committed[0] == contract.height - 100
    expected = f"{packs} packs in {contract.height - 100} transactions"
    assert f"Added for ever: {expected}" in capsys.readouterr().out
    made = " ".join(tables.make([result]).split())
    assert f"Added for ever: {expected}" in made


def test_what_was_added_but_not_read_is_called_planned():
    unread = a_result(after={"heights": None, "rows": None, "transactions": None})
    said = tables.what_was_added(unread)
    assert "could not be read" in said and "Planned were 1 packs in 3 transactions" in said
    assert "Added for ever" not in said


def test_what_was_there_before_is_not_counted_as_added():
    said = tables.what_was_added(a_result())
    assert said.startswith("Added for ever: 1 packs in 3 transactions.")


def test_packs_of_a_write_without_an_outcome_are_not_called_certain():
    said = tables.what_was_added(a_result(waiting=2))
    assert "2 writes" in said and "may" in said


# --- Limits of time ---


def test_the_limits_of_time_count_the_sleep_of_the_computer(monkeypatch, tmp_path):
    run_ = a_run(tmp_path)
    logins = []
    monkeypatch.setattr(measure.Staff, "log_in", lambda self: logins.append(self.org))
    staff = measure.Staff("pharmacy", "e", "p", since=measure.clock())
    run_.may_go_on()
    staff.fresh()
    assert logins == []
    # monotonic() stands still while the computer sleeps; this clock does not.
    slept = measure.clock() + measure.LONGEST_SECONDS
    monkeypatch.setattr(measure, "clock", lambda: slept)
    staff.fresh()
    assert logins == ["pharmacy"]
    with pytest.raises(measure.Stop, match="too long"):
        run_.may_go_on()


def test_the_clock_of_the_limits_is_the_one_since_the_start_of_the_computer():
    since_start = time.clock_gettime(time.CLOCK_BOOTTIME)
    assert since_start <= measure.clock() < since_start + 5


def test_each_table_of_the_checks_says_that_the_limit_was_not_there():
    checks = [
        level([one_round([20.0] * 30)], part="check", pack=pack) for pack in ("unused", "used")
    ]
    made = tables.make([a_result(levels=checks)])
    for section in made.split("### ")[1:]:
        assert "without the web server's limit" in " ".join(section.split())


def test_the_readme_has_the_limits_of_a_complete_run():
    readme = " ".join((measure.ROOT / "README.md").read_text().split())
    assert f"at least {measure.LEAST_PERCENT} % of the planned requests" in readme
    assert f"more than {measure.MOST_LOST} lost answers" in readme
