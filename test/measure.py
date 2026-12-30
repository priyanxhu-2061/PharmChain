"""Measures how fast the running system answers: "bash app.sh measure [--short] [--name NAME]".
Tables from what was measured: "bash app.sh measure --tables [--check]".

It writes to the real ledger and database, and packs on the ledger can never be removed. So it
says beforehand how many it adds, and goes on only when the person has typed the word. No secret,
label or code of a pack is printed or stored, also not when something fails.

Beside it: measure_machine.py reads facts about the system, measure_judging.py judges packs in the
test database, and measure_tables.py makes the tables.
"""

import argparse
import base64
import getpass
import json
import os
import platform
import random
import re
import signal
import ssl
import sys
import threading
import time
import traceback
import uuid
from collections import Counter, deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import measure_tables as tables
from measure_judging import judging_database, maintenance
from measure_machine import ORGS, ROOT, TABLES, Machine, Stop, block_settings
from sqlalchemy.exc import SQLAlchemyError

from app.detection import features, forest, rules
from app.detection.checks import Check, Pack

FOLDER = tables.FOLDER
# The API's own port, which only this computer reaches: no TLS, and no limit of the web server.
API = "http://127.0.0.1:8000"
WEB = "https://localhost:5173"
THIS_COMPUTER = "cloud-4cpu"
WORD = "measure"
# Longer than the API waits for a gateway (120 s).
TIMEOUT = 150
# A session lasts 15 minutes. A new one is taken before a round, and no round takes 5 minutes.
SESSION_SECONDS = 600
# Between two sendings of the buyer alone. The web server allows 5 checks a second.
PACE = 0.3
WARM_CHECKS = 3
# The most that the contract takes at once.
LARGEST_SHIPMENT = 100
# After so long no new round begins.
LONGEST_SECONDS = 3600
# Seconds from the sale of a pack to the use of its code, for which planned_alerts() asks the score.
# Close together, because the score changes in steps.
AGES = range(0, LONGEST_SECONDS + 1200, 5)
SEED = 7


# --- The plan ---


def shares(total: int, rounds: int) -> list[int]:
    return [total // rounds + (number < total % rounds) for number in range(rounds)]


def order(levels: list, what: str, number: int) -> list:
    """The levels in the order of this round, the same in every run."""
    mixed = list(levels)
    random.Random(f"{SEED} {what} {number}").shuffle(mixed)
    return mixed


@dataclass(frozen=True)
class Plan:
    """How many requests of each kind, over all rounds. Everything else follows from it."""

    kind: str
    rounds: int
    # Packs in one request -> requests.
    register: dict[int, int]
    # Packs in one shipment -> shipments, each of which is accepted.
    ship: dict[int, int]
    # At the same time -> sales, and as many uses.
    writes: dict[int, int]
    # At the same time -> checks of unused packs, and as many of used ones.
    checks: dict[int, int]
    # Checks by one buyer alone, through the web server.
    alone: int
    # Checks of a pack -> how often it is judged, in the test database.
    judge: dict[int, int]

    # The "+ 1" in these is the one request before each part that is not counted.

    @property
    def packs(self) -> int:
        return sum(size * count for size, count in self.register.items()) + 1

    @property
    def sold(self) -> int:
        return sum(self.writes.values()) + 1

    @property
    def supplies(self) -> list[int]:
        """Packs in each shipment to the pharmacy, which is not measured."""
        whole, rest = divmod(self.sold, LARGEST_SHIPMENT)
        return [LARGEST_SHIPMENT] * whole + [rest] * (rest > 0)

    @property
    def shipments(self) -> int:
        return sum(self.ship.values()) + 1 + len(self.supplies)

    @property
    def requests_for_packs(self) -> int:
        return sum(self.register.values()) + 1

    @property
    def transactions(self) -> int:
        # The first is the batch. Each shipment is sent and accepted, each sold pack sold and used.
        return 1 + self.requests_for_packs + 2 * self.shipments + 2 * self.sold

    @property
    def scans(self) -> int:
        """Rows of checks. The use of a code is one too."""
        return 2 * (sum(self.checks.values()) + WARM_CHECKS) + self.alone + self.sold

    @property
    def checks_of_a_used_pack(self) -> int:
        """At most, after the use of its code."""
        return -(-(sum(self.checks.values()) + WARM_CHECKS) // self.sold)

    @property
    def rows(self) -> dict[str, int]:
        shipped = sum(size * count for size, count in self.ship.items()) + 1 + self.sold
        counts = {
            "medicines": 1,
            "medicine_batches": 1,
            "unit_groups": self.requests_for_packs,
            "medicine_units": self.packs,
            "scratch_verifiers": self.packs,
            "shipments": self.shipments,
            "shipment_items": shipped,
            "sales": self.sold,
            "redemptions": self.sold,
            "scan_records": self.scans,
            "blockchain_transactions": self.transactions,
            # One for each transaction, and one for the medicine.
            "audit_logs": self.transactions + 1,
            "suspicious_activities": 0,
        }
        return {name: counts[name] for name in TABLES}

    @property
    def minutes(self) -> float:
        """An estimate, on the careful side: 2.5 s for each write that waits for its block."""

        def waves(levels: dict[int, int]) -> int:
            return sum(
                -(-share // at_once)
                for at_once, count in levels.items()
                for share in shares(count, self.rounds)
            )

        waits = 1 + self.requests_for_packs + 2 * self.shipments + 2 * (waves(self.writes) + 1)
        # A check takes far less, but four processors do not do more than about four at once.
        checks = 2 * sum(count / min(at_once, 4) for at_once, count in self.checks.items())
        judged = sum(self.judge.values())
        return (2.5 * waits + 0.1 * checks + PACE * self.alone + 0.02 * judged + 10) / 60


COMPLETE = Plan(
    kind="complete",
    rounds=3,
    register=dict.fromkeys((1, 10, 50, 100), 10),
    ship=dict.fromkeys((10, 100), 10),
    writes={1: 30, 4: 60, 8: 80, 16: 100},
    checks=dict.fromkeys((1, 4, 8, 16, 32), 200),
    alone=30,
    judge=dict.fromkeys((1, 50, 500), 200),
)
# A trial of every part. No level has enough packs for a figure to rest on.
SHORT = Plan(
    kind="short",
    rounds=2,
    register={1: 2, 10: 2, 100: 1},
    ship={10: 2, 100: 1},
    writes={1: 4, 4: 8, 8: 16},
    checks={1: 20, 16: 32},
    alone=5,
    judge={1: 20, 50: 20, 500: 20},
)


def planned_alerts(plan: Plan) -> list[str]:
    """The rules, or SCORE, that the planned checks would set off. The application's own judge and
    score are asked after each check of a pack, for all the times that can lie between them."""
    trained = forest.load(forest.MODEL)
    start = datetime(2027, 1, 1, tzinfo=UTC)
    found = set()

    def look(checks: list[Check], sale_at: datetime | None, used_at: datetime | None) -> None:
        now = checks[-1].at
        pack = Pack(checks, sale_at, used_at, "buyer" if used_at else None)
        found.update(finding.rule for finding in rules.judge(pack, now))
        if trained.score(features.of(pack, now)) > trained.limit:
            found.add("SCORE")

    def scan(at: datetime) -> Check:
        return Check(at, "buyer", "SCAN", "NONE", "READY")

    # A pack that is not sold is checked once at most.
    look([scan(start)], None, None)
    use = Check(start, "buyer", "REDEEM", "RIGHT", "PASSED")
    gaps = [timedelta(seconds=each) for each in (0.01, 1, 10, 60, 300, 900, 1800, 3600)]
    for age in AGES:
        sale_at = start - timedelta(seconds=age)
        look([use], sale_at, start)
        if age % 300:
            continue
        for first in gaps:
            for later in gaps:
                times = [start + first + later * n for n in range(plan.checks_of_a_used_pack)]
                for count in range(1, len(times) + 1):
                    look([use, *map(scan, times[:count])], sale_at, start)
    return sorted(found)


# --- One round of requests ---


@dataclass
class Job:
    """One request, and what makes its answer complete and right."""

    path: str
    body: dict = field(repr=False)
    right: Callable[[int, dict], bool]
    # Only for such an answer. What a failed or unclear request was about is not used any more: no
    # page of the application settles a write that waits, only "app.sh reconcile" does.
    done: Callable[[dict], None]
    staff: "Staff | None" = None
    # For a write to the ledger.
    key: str | None = None


def send(client: httpx.Client, job: Job) -> httpx.Response | httpx.HTTPError:
    headers = dict(job.staff.headers) if job.staff else {}
    if job.key:
        headers["Idempotency-Key"] = job.key
    try:
        return client.post(job.path, json=job.body, headers=headers)
    except httpx.HTTPError as error:
        return error


def kind_of(job: Job, answer: httpx.Response | httpx.HTTPError) -> str | None:
    """None for a complete and right answer, otherwise what it was, in words that quote nothing."""
    if isinstance(answer, httpx.HTTPError):
        return f"lost: {type(answer).__name__}"
    try:
        body = answer.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        return str(answer.status_code)
    try:
        right = job.right(answer.status_code, body)
    except (KeyError, TypeError):
        right = False
    if right:
        job.done(body)
        return None
    word = body.get("code") or body.get("result")
    known = isinstance(word, str) and re.fullmatch(r"[A-Z][A-Z_]{1,47}", word)
    return f"{answer.status_code} {word}" if known else str(answer.status_code)


@dataclass
class Round:
    planned: int
    sent: int = 0
    # Milliseconds, of complete and right answers only.
    times: list[float] = field(default_factory=list)
    others: Counter = field(default_factory=Counter)
    # Each job without such an answer, and the kind of answer.
    left: list[tuple[Any, str]] = field(default_factory=list)
    # From the first sending to the last answer of any kind.
    seconds: float = 0.0
    # Seconds of work: of this program, and of the whole computer. None where it cannot be read.
    program: float = 0.0
    computer: float | None = None

    def stored(self) -> dict:
        return {
            "planned": self.planned,
            "sent": self.sent,
            "times_ms": [round(each, 3) for each in self.times],
            "others": dict(sorted(self.others.items())),
            "seconds": round(self.seconds, 4),
            "program_processor_seconds": round(self.program, 4),
            "computer_processor_seconds": self.computer and round(self.computer, 4),
        }


def computer_seconds() -> float | None:
    """The work of all processors since the start of the computer."""
    try:
        with open("/proc/stat") as file:
            fields = [int(each) for each in file.readline().split()[1:8]]
    except (OSError, ValueError):
        return None
    user, nice, system, _idle, _waiting, irq, softirq = fields
    return (user + nice + system + irq + softirq) / os.sysconf("SC_CLK_TCK")


def run_round(
    jobs: list,
    at_once: int,
    *,
    connect: Callable[[], Any],
    send: Callable[[Any, Any], Any],
    kind_of: Callable[[Any, Any], str | None],
    stop: threading.Event,
    pace: float = 0.0,
) -> Round:
    """So many workers send the jobs, each the next one as soon as its last is answered. After stop
    is set, nothing more is sent, and what was sent is waited for."""
    found = Round(len(jobs))
    waiting, lock = deque(jobs), threading.Lock()
    moments: list[tuple[float, float]] = []
    faults: list[BaseException] = []
    before: list[float | None] = []
    ready = threading.Barrier(
        at_once, action=lambda: before.extend((time.process_time(), computer_seconds()))
    )

    def work() -> None:
        try:
            with connect() as client:
                ready.wait()
                while not stop.is_set():
                    with lock:
                        if not waiting:
                            return
                        job = waiting.popleft()
                    began = time.perf_counter()
                    answer = send(client, job)
                    ended = time.perf_counter()
                    kind = kind_of(job, answer)
                    with lock:
                        moments.append((began, ended))
                        if kind is None:
                            found.times.append((ended - began) * 1000)
                        else:
                            found.others[kind] += 1
                            found.left.append((job, kind))
                    if pace:
                        time.sleep(max(0.0, began + pace - time.perf_counter()))
        except BaseException as fault:
            faults.append(fault)
            ready.abort()

    # Daemons, so that a second interruption ends the program although an answer is still awaited.
    workers = [threading.Thread(target=work, daemon=True) for _ in range(at_once)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    after = time.process_time(), computer_seconds()
    real = [each for each in faults if not isinstance(each, threading.BrokenBarrierError)]
    if real:
        raise real[0]
    found.sent = len(moments)
    if moments:
        found.seconds = max(ended for _, ended in moments) - min(began for began, _ in moments)
    found.program = after[0] - before[0]
    if None not in (after[1], before[1]):
        found.computer = after[1] - before[1]
    return found


# --- Who sends ---


def web_certificate() -> ssl.SSLContext:
    """Trusts the web server's own certificate and no other. It is no secret."""
    return ssl.create_default_context(cafile=ROOT / "secrets" / "web-cert.pem")


def open_client(base: str, verify: ssl.SSLContext | bool = False) -> httpx.Client:
    # Without the proxy settings of the environment: nothing here may leave this computer. "verify"
    # means nothing without TLS, and False saves each worker from reading the list of authorities.
    return httpx.Client(base_url=base, verify=verify, timeout=TIMEOUT, trust_env=False)


@contextmanager
def connected(base: str, verify: ssl.SSLContext | bool = False) -> Iterator[httpx.Client]:
    """With its connection open, so that opening it is in no time."""
    with open_client(base, verify) as client:
        try:
            client.get("/api/v1/health")
        except httpx.HTTPError:
            pass  # the requests that count will show it
        yield client


@dataclass
class Staff:
    """An existing user of one organisation, with one session for all their requests."""

    org: str
    email: str = field(repr=False)
    password: str = field(repr=False)
    headers: dict[str, str] = field(default_factory=dict, repr=False)
    since: float = 0.0

    def log_in(self) -> None:
        with open_client(API) as client:
            body = {"email": self.email, "password": self.password}
            try:
                answer = client.post("/api/v1/auth/login", json=body)
            except httpx.HTTPError as error:
                raise Stop(f"The API was lost at a login ({type(error).__name__}).") from None
        if answer.status_code != 200:
            raise Stop(f"The user of the {self.org} cannot log in ({answer.status_code}).")
        signed_in = answer.json()
        if signed_in["user"]["mspId"] != ORGS[self.org]:
            raise Stop(f"The user given for the {self.org} belongs to another organisation.")
        # The cookie is Secure, and this is plain HTTP inside this computer, so it goes by hand.
        self.headers = {
            "Cookie": f"medishield_session={answer.cookies['medishield_session']}",
            "X-CSRF-Token": signed_in["csrfToken"],
        }
        self.since = time.monotonic()

    def fresh(self) -> None:
        if time.monotonic() - self.since >= SESSION_SECONDS:
            self.log_in()

    def read(self, path: str, **query) -> Any:
        self.fresh()
        with open_client(API) as client:
            try:
                answer = client.get(path, params=query, headers=self.headers)
            except httpx.HTTPError as error:
                raise Stop(f"The API was lost ({type(error).__name__}).") from None
        if answer.status_code != 200:
            raise Stop(f"The API answered {answer.status_code} to a question of the {self.org}.")
        return answer.json()


def ask_for_staff() -> dict[str, Staff]:
    """As for "app.sh test-ui": UI_EMAIL_<ORGANISATION> and UI_PASSWORD_<ORGANISATION>, or asked."""
    staff = {}
    for org in ORGS:
        email = os.environ.get(f"UI_EMAIL_{org.upper()}") or f"admin@{org}.medishield.example"
        password = os.environ.get(f"UI_PASSWORD_{org.upper()}")
        if not password and sys.stdin.isatty():
            password = getpass.getpass(f"Password of {email}: ")
        if not password:
            raise Stop(f"No password for the user of the {org}. Nothing was written.")
        staff[org] = Staff(org, email, password)
    return staff


# --- The run ---


@dataclass(eq=False)
class MeasuredPack:
    """What its buyer has: the label, the scratch code and one device."""

    code: str = field(repr=False)
    label: str = field(repr=False)
    scratch: str = field(repr=False)
    device: str = field(repr=False)
    # After the use of its code.
    checks: int = 0


def new_pack(label: dict) -> MeasuredPack:
    device = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")
    text_of_label = label["qrText"].partition("#")[2]
    return MeasuredPack(label["unitCode"], text_of_label, label["scratchCode"], device)


def take(packs: list, count: int) -> list:
    """Removes and returns the first ones, as many as there are."""
    taken = packs[:count]
    del packs[:count]
    return taken


def whole(body: dict) -> bool:
    return body["pending"] is False and bool(body["txId"])


class Run:
    def __init__(self, plan: Plan, staff: dict[str, Staff], result: dict, file: Path) -> None:
        self.plan, self.staff, self.result, self.file = plan, staff, result, file
        self.stop = threading.Event()
        self.began = time.monotonic()
        self.name = ""
        self.batch_id = ""
        # Where the packs are. One whose last request had no right answer is in no list.
        self.registered: list[MeasuredPack] = []
        self.at_distributor: list[MeasuredPack] = []
        self.at_pharmacy: list[MeasuredPack] = []
        self.sold: list[MeasuredPack] = []
        self.used: list[MeasuredPack] = []

    def everything(self) -> None:
        self.prepare()
        self.registrations()
        self.shipments()
        self.supply()
        self.sales()
        self.uses()
        self.checks()
        self.one_buyer_alone()
        self.judging()

    # --- What all parts share ---

    def may_go_on(self) -> None:
        if self.stop.is_set():
            raise Stop("interrupted")
        if time.monotonic() - self.began >= LONGEST_SECONDS:
            raise Stop("it took too long")

    def levels(self, part: str, at_once=(1,), sizes=(None,), pack: str | None = None) -> list[dict]:
        """New levels in the result, in the order of the plan."""
        made = [
            {"part": part, "at_once": number, "size": size, "pack": pack, "rounds": []}
            for number in at_once
            for size in sizes
        ]
        self.result["levels"] += made
        return made

    def measure(self, level: dict, jobs: list, *, planned: int, **more) -> None:
        """Fewer jobs than planned are named in the result, not passed over."""
        self.may_go_on()
        for each in self.staff.values():
            each.fresh()
        usual = {"connect": lambda: connected(API), "send": send, "kind_of": kind_of}
        found = run_round(jobs, level["at_once"], stop=self.stop, **usual | more)
        found.planned = planned
        level["rounds"].append(found.stored())
        self.save()
        said = f"  {level['part']}" + f" {level['pack']}" * bool(level["pack"])
        said += f", {level['size']} in one" * bool(level["size"])
        said += f", {level['at_once']} at the same time: {len(found.times)} of {found.planned}"
        if found.times:
            said += f", median {tables.shown(tables.median(found.times))} ms"
        if found.others:
            said += f"; others {dict(found.others)}"
        print(said, flush=True)
        self.may_go_on()

    def must(self, job: Job, what: str) -> None:
        """One request that is not counted, and that the rest needs."""
        self.may_go_on()
        if job.staff:
            job.staff.fresh()
        with connected(API) as client:
            kind = kind_of(job, send(client, job))
        if kind is not None:
            raise Stop(f"{what} did not succeed: {kind}")

    def save(self) -> None:
        self.result["minutes"] = round((time.monotonic() - self.began) / 60, 1)
        store(self.file, self.result)

    # --- The requests ---

    def write(self, org: str, path: str, body: dict, right, done) -> Job:
        return Job(f"/api/v1{path}", body, right, done, self.staff[org], str(uuid.uuid4()))

    def registration(self, count: int) -> Job:
        def right(status: int, body: dict) -> bool:
            return (
                status == 201 and body["status"] == "COMMITTED" and bool(body["txId"])
                and len(body["unitCodes"]) == len(body["labels"]) == count
            )  # fmt: skip

        return self.write(
            "manufacturer", f"/batches/{self.batch_id}/units", {"count": count}, right,
            lambda body: self.registered.extend(map(new_pack, body["labels"])),
        )  # fmt: skip

    def shipment(self, sender: str, receiver: str, packs: list, sent: list) -> Job:
        """In sent: its ID and packs, for the acceptance."""
        codes = [each.code for each in packs]

        def right(status: int, body: dict) -> bool:
            same = sorted(body["unitCodes"]) == sorted(codes)
            return status == 201 and body["status"] == "OPEN" and whole(body) and same

        return self.write(
            sender, "/shipments", {"toMsp": ORGS[receiver], "unitCodes": codes}, right,
            lambda body: sent.append((body["id"], packs)),
        )  # fmt: skip

    def acceptance(self, receiver: str, shipment_id: str, packs: list, stock: list) -> Job:
        def right(status: int, body: dict) -> bool:
            return status == 200 and body["status"] == "ACCEPTED" and whole(body)

        return self.write(
            receiver, f"/shipments/{shipment_id}/accept", {}, right, lambda _: stock.extend(packs)
        )

    def sale(self, pack: MeasuredPack) -> Job:
        def right(status: int, body: dict) -> bool:
            return status == 201 and whole(body) and body["unitCode"] == pack.code

        return self.write(
            "pharmacy", "/sales", {"unitCode": pack.code}, right, lambda _: self.sold.append(pack)
        )

    # The buyer is not signed in.

    def use(self, pack: MeasuredPack) -> Job:
        def right(status: int, body: dict) -> bool:
            # Without a reference the check was not stored, so less was done than usual.
            return status == 200 and body["result"] == "PASSED" and bool(body["reference"])

        body = {"label": pack.label, "device": pack.device, "code": pack.scratch}
        return Job(
            "/api/v1/verify/redeem", body, right, lambda _: self.used.append(pack),
            key=str(uuid.uuid4()),
        )  # fmt: skip

    def check(self, pack: MeasuredPack) -> Job:
        def right(status: int, body: dict) -> bool:
            # READY for a used pack too: whether a pack is used is told only after its code.
            return (
                status == 200 and body["result"] == "READY" and bool(body["reference"])
                and body["pack"]["batchNo"] == self.name
            )  # fmt: skip

        body = {"label": pack.label, "device": pack.device}
        return Job("/api/v1/verify/scan", body, right, lambda _: None)

    # --- The parts ---

    def prepare(self) -> None:
        self.name = self.result["batch"]
        maker = self.staff["manufacturer"]
        made = []
        medicine = {
            "code": self.name, "brandName": "PERF measurement", "genericName": "none",
            "strength": "none", "dosageForm": "none",
        }  # fmt: skip
        self.must(
            Job("/api/v1/medicines", medicine, lambda status, body: status == 201,
                lambda body: made.append(body["id"]), maker),
            "The medicine",
        )  # fmt: skip
        today = datetime.now(UTC).date()
        batch = {
            "medicineId": made[0], "batchNo": self.name,
            "manufactureDate": (today - timedelta(days=1)).isoformat(),
            "expiryDate": (today + timedelta(days=730)).isoformat(),
        }  # fmt: skip
        self.must(
            self.write(
                "manufacturer", "/batches", batch,
                lambda status, body: status == 201 and body["status"] == "COMMITTED",
                lambda body: made.append(body["id"]),
            ),
            "The batch",
        )  # fmt: skip
        self.batch_id = made[1]

    def registrations(self) -> None:
        self.must(self.registration(1), "The first registration")
        levels = self.levels("register", sizes=self.plan.register)
        for number in range(self.plan.rounds):
            for level in order(levels, "register", number):
                size = level["size"]
                if count := shares(self.plan.register[size], self.plan.rounds)[number]:
                    jobs = [self.registration(size) for _ in range(count)]
                    self.measure(level, jobs, planned=count)

    def move(self, sender: str, receiver: str, packs: list, stock: list) -> None:
        """A shipment and its acceptance that are not counted."""
        sent = []
        self.must(self.shipment(sender, receiver, packs, sent), "A shipment")
        self.must(self.acceptance(receiver, *sent[0], stock), "An acceptance")

    def shipments(self) -> None:
        self.move("manufacturer", "distributor", take(self.registered, 1), self.at_distributor)
        sending = self.levels("ship", sizes=self.plan.ship)
        accepting = self.levels("accept", sizes=self.plan.ship)
        for number in range(self.plan.rounds):
            for ship, accept in order(list(zip(sending, accepting, strict=True)), "ship", number):
                size, sent, jobs = ship["size"], [], []
                count = shares(self.plan.ship[size], self.plan.rounds)[number]
                while len(jobs) < count and len(self.registered) >= size:
                    packs = take(self.registered, size)
                    jobs.append(self.shipment("manufacturer", "distributor", packs, sent))
                if count:
                    self.measure(ship, jobs, planned=count)
                    accepted = [
                        self.acceptance("distributor", *each, self.at_distributor) for each in sent
                    ]
                    self.measure(accept, accepted, planned=count)

    def supply(self) -> None:
        for count in self.plan.supplies:
            packs = take(self.at_distributor, count)
            if packs:
                self.move("distributor", "pharmacy", packs, self.at_pharmacy)

    def one_after_another(self, part: str, packs: list, job: Callable[[MeasuredPack], Job]) -> None:
        """Sales, or uses: one for each pack, with more and more at the same time."""
        if not packs:
            raise Stop(f"no pack is left for: {part}")
        self.must(job(take(packs, 1)[0]), f"The first {part}")
        levels = self.levels(part, at_once=self.plan.writes)
        for number in range(self.plan.rounds):
            for level in order(levels, part, number):
                count = shares(self.plan.writes[level["at_once"]], self.plan.rounds)[number]
                jobs = [job(each) for each in take(packs, count)]
                self.measure(level, jobs, planned=count)

    def sales(self) -> None:
        self.one_after_another("sale", self.at_pharmacy, self.sale)

    def uses(self) -> None:
        self.one_after_another("use", self.sold, self.use)

    def next_used(self, count: int) -> list[MeasuredPack]:
        """In turn, and none more often than planned_alerts() has looked at."""
        chosen = []
        for _ in range(count):
            pack = min(self.used, key=lambda each: each.checks, default=None)
            if pack is None or pack.checks >= self.plan.checks_of_a_used_pack:
                break
            pack.checks += 1
            chosen.append(pack)
        return chosen

    def next_unused(self, count: int) -> list[MeasuredPack]:
        """Each once at most."""
        return take(self.registered, count)

    def checks(self) -> None:
        # One list from here on.
        self.registered += take(self.at_distributor, len(self.at_distributor))
        choose = {"unused": self.next_unused, "used": self.next_used}
        for packs in choose.values():
            for pack in packs(WARM_CHECKS):
                self.must(self.check(pack), "The first check")
        levels = [
            level
            for pack in choose
            for level in self.levels("check", at_once=self.plan.checks, pack=pack)
        ]
        for number in range(self.plan.rounds):
            for level in order(levels, "check", number):
                count = shares(self.plan.checks[level["at_once"]], self.plan.rounds)[number]
                jobs = [self.check(pack) for pack in choose[level["pack"]](count)]
                self.measure(level, jobs, planned=count)

    def one_buyer_alone(self) -> None:
        verify = web_certificate()
        (level,) = self.levels("alone", pack="unused")
        for count in shares(self.plan.alone, self.plan.rounds):
            jobs = [self.check(pack) for pack in self.next_unused(count)]
            self.measure(
                level, jobs, planned=count, connect=lambda: connected(WEB, verify), pace=PACE
            )

    def judging(self) -> None:
        with judging_database(self.plan.judge) as judge:
            for checks in self.plan.judge:
                for _ in range(5):
                    judge.judge(checks)
            levels = self.levels("judge", sizes=self.plan.judge)
            for number in range(self.plan.rounds):
                for level in order(levels, "judge", number):
                    checks = level["size"]
                    count = shares(self.plan.judge[checks], self.plan.rounds)[number]
                    self.measure(
                        level, [checks] * count, planned=count,
                        connect=lambda: nullcontext(judge),
                        send=lambda judge, checks: judge.judge(checks),
                        kind_of=lambda checks, kind: kind,
                    )  # fmt: skip


def open_alerts(regulator: Staff, batch_no: str) -> tuple[int, int]:
    """All, and those about packs of this batch."""
    total = mine = 0
    for offset in range(0, 1_000_000, 100):
        packs = regulator.read("/api/v1/alerts", limit=100, offset=offset)
        for pack in packs:
            total += len(pack["rules"])
            mine += len(pack["rules"]) * (pack["batchNo"] == batch_no)
        if len(packs) < 100:
            break
    return total, mine


# --- Files, names and the question ---


def stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S")


def store(file: Path, result: dict) -> None:
    """Whole or not at all, so that a file which was there stays readable."""
    file.parent.mkdir(parents=True, exist_ok=True)
    part = file.with_name(file.name + ".part")
    part.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    part.replace(file)


def checked_name(name: str) -> str:
    good = re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", name)
    if not good or re.search(r"-(short|incomplete)(-|$)", name):
        raise Stop(
            "The name of the computer has up to 40 small letters, digits and hyphens, and does not "
            "say short or incomplete."
        )
    if name == platform.node().lower():
        raise Stop(
            "This is the computer's name in its network, which is not for a published file. Choose "
            "another, such as laptop-8cpu."
        )
    return name


def check_same_computer(name: str, computer: dict) -> None:
    for file in FOLDER.glob("*.json"):
        other = json.loads(file.read_text(encoding="utf-8"))
        same = all(
            other["computer"][each] == computer[each] for each in ("processor", "processors")
        )
        if other["name"] == name and not same:
            raise Stop(
                f"The results named {name} are from another computer. Give this one a name of its "
                "own: --name NAME"
            )


def confirm(plan: Plan, batch: str, file: str, read: Callable[[str], str]) -> None:
    print(
        f"""\
This measures the running system ({plan.kind} run), for about {plan.minutes:.0f} minutes. Use the
computer for nothing else meanwhile. It writes to the REAL ledger and the REAL database:

  {plan.packs} packs, in one medicine and one batch named {batch}
  {plan.transactions} transactions on the ledger, in at most as many blocks
  {plan.scans} checks by pretended buyers, among {sum(plan.rows.values())} new rows in the database

THESE PACKS CAN NEVER BE REMOVED from the ledger. Only deleting the whole system does that.
The checks are planned so that they raise no alert. The result goes to results/performance/{file}
and replaces an earlier one of that name."""
    )
    try:
        answer = read(f"Type {WORD} to go on: ")
    except EOFError:
        answer = ""
    if answer.strip() != WORD:
        raise Stop("Nothing was written and nothing was measured.")


def check_health(machine: Machine) -> None:
    problems = machine.unhealthy()
    for base, name in ((API, "the API on port 8000"), (WEB, "the web server on port 5173")):
        try:
            with open_client(base, web_certificate()) as client:
                status = client.get("/api/v1/health", timeout=10).status_code
        except (httpx.HTTPError, OSError):
            status = None
        if status != 200:
            problems.append(f"{name} does not answer as it should")
    try:
        maintenance("SELECT 1")
    except SQLAlchemyError:
        problems.append("the test database does not answer")
    if problems:
        raise Stop(f"Nothing was written, because {'; '.join(problems)}.")


def attempt(read: Callable[[], Any]) -> Any:
    """At the end of a run, where a missing figure must not cost the others."""
    try:
        return read()
    except Exception:
        return None


def what_failed(fault: Exception) -> str:
    """Never its message, which could quote what was sent."""
    here = Path(__file__).parent
    ours = [
        each
        for each in traceback.extract_tb(fault.__traceback__)
        if Path(each.filename).parent == here
    ][-1]
    return f"{type(fault).__name__} at line {ours.lineno} of test/{Path(ours.filename).name}"


@contextmanager
def signals(stop: threading.Event) -> Iterator[None]:
    """The first one ends the run in order. One that comes 2 seconds later or more ends it at once:
    the same key press can arrive twice, through the shell and through uv."""
    first: list[float] = []

    def caught(number, frame) -> None:
        if first and time.monotonic() - first[0] > 2:
            raise KeyboardInterrupt
        if not first:
            first.append(time.monotonic())
            stop.set()
            print("Stopping. What was sent is still waited for.", file=sys.stderr, flush=True)

    numbers = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    earlier = {number: signal.signal(number, caught) for number in numbers}
    try:
        yield
    finally:
        for number, handler in earlier.items():
            signal.signal(number, handler)


def measure_system(plan: Plan, name: str, machine: Machine, read: Callable[[str], str]) -> int:
    check_health(machine)
    computer = machine.computer()
    check_same_computer(name, computer)
    block = block_settings()
    if found := planned_alerts(plan):
        raise Stop(f"Nothing was written: these checks would raise alerts ({', '.join(found)}).")
    now = stamp()
    batch = f"PERF-{now}"
    stem = name + "-short" * (plan.kind == "short")
    confirm(plan, batch, f"{stem}.json", read)

    staff = ask_for_staff()
    for each in staff.values():
        each.log_in()
    statuses = {
        each["mspId"]: each["ledgerStatus"]
        for each in staff["regulator"].read("/api/v1/organisations", limit=100)
    }
    if any(statuses.get(msp_id) != "APPROVED" for msp_id in ORGS.values()):
        raise Stop("Nothing was written, because not all four organisations are approved.")
    before, _ = open_alerts(staff["regulator"], batch)
    pending = machine.pending()
    commit, changed = machine.commit()
    result = {
        "format": 1,
        "name": name,
        "kind": plan.kind,
        "complete": False,
        "stopped": "it ended without a word",
        "date": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "minutes": 0.0,
        "commit": commit,
        "changed_files": changed,
        "batch": batch,
        "computer": computer,
        "versions": machine.versions() | {"python_program": platform.python_version()},
        "block": block,
        "load_before": round(os.getloadavg()[0], 2),
        "planned": {
            "packs": plan.packs, "transactions": plan.transactions, "rows": plan.rows,
        },
        "before": {"heights": machine.heights(), "rows": machine.rows()},
        "after": None,
        "alerts": {"before": before, "after": None, "of_this_run": None},
        "waiting": None,
        "not_judged": None,
        "levels": [],
    }  # fmt: skip
    since = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    run = Run(plan, staff, result, FOLDER / f"{stem}-incomplete-{now}.json")
    with signals(run.stop):
        try:
            run.everything()
            result["complete"], result["stopped"] = True, None
        except Stop as reason:
            result["stopped"] = str(reason)
        except KeyboardInterrupt:
            result["stopped"] = "interrupted twice, so writes may still be on their way"
        except Exception as fault:
            result["stopped"] = what_failed(fault)
        result["after"] = {"heights": attempt(machine.heights), "rows": attempt(machine.rows)}
        after = attempt(lambda: open_alerts(staff["regulator"], batch)) or (None, None)
        result["alerts"] |= {"after": after[0], "of_this_run": after[1]}
        waiting = attempt(machine.pending)
        result["waiting"] = None if waiting is None else waiting - pending
        result["not_judged"] = attempt(lambda: machine.not_judged(since))
        run.save()
    file = run.file
    if result["complete"]:
        file = file.replace(FOLDER / f"{stem}.json")
    report(result, file)
    return 0 if result["complete"] else 1


def report(result: dict, file: Path) -> None:
    alerts_, plan = result["alerts"], result["planned"]
    print(f"\nMeasured in {result['minutes']} minutes: results/performance/{file.name}")
    if not result["complete"]:
        print(f"INCOMPLETE: {result['stopped']}. What was measured until then is kept.")
    else:
        print(f"Added for ever: {plan['packs']} packs in {plan['transactions']} transactions.")
    if alerts_["of_this_run"] is None:
        print("WARNING: the open alerts could not be read at the end.")
    elif alerts_["of_this_run"] or alerts_["after"] != alerts_["before"]:
        print(
            f"WARNING: {alerts_['of_this_run']} new alerts are about packs of this run. "
            f"Open before: {alerts_['before']}, after: {alerts_['after']}."
        )
    else:
        print(f"No new alert: {alerts_['before']} open before and after.")
    if result["waiting"]:
        print(
            f"WARNING: {result['waiting']} writes have no known outcome. After five minutes, run: "
            "bash app.sh reconcile"
        )
    if result["not_judged"]:
        print(f"WARNING: {result['not_judged']} checks were answered without judging the pack.")
    print("Make the tables: bash app.sh measure --tables")


def main(
    arguments: list[str],
    machine: Machine | None = None,
    read: Callable[[str], str] | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="app.sh measure", allow_abbrev=False)
    parser.add_argument("--short", action="store_true", help="a trial of about 2 minutes")
    parser.add_argument("--name", help=f"of this computer in the results (else {THIS_COMPUTER})")
    parser.add_argument("--tables", action="store_true", help="make the tables, measure nothing")
    parser.add_argument(
        "--check", action="store_true", help="with --tables: compare, write nothing"
    )
    options = parser.parse_args(arguments)
    if (options.tables and (options.short or options.name)) or (
        options.check and not options.tables
    ):
        parser.error("--tables goes with --check only")
    try:
        if options.tables:
            tables.write(options.check)
            return 0
        name = checked_name(THIS_COMPUTER if options.name is None else options.name)
        if read is None:
            if not sys.stdin.isatty():
                raise Stop("This asks before it writes: run it in a terminal. Nothing was written.")
            read = input
        return measure_system(
            SHORT if options.short else COMPLETE, name, machine or Machine(), read
        )
    except tables.Refused as reason:
        print(reason, file=sys.stderr)
    except KeyboardInterrupt:
        print("Interrupted before anything was written.", file=sys.stderr)
    except Exception as fault:
        print(f"Nothing was measured: {what_failed(fault)}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
