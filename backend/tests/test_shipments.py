"""Shipping units, and accepting, rejecting or cancelling a shipment."""

import threading
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import timedelta
from functools import partial

import httpx
import pytest
from conftest import browser, log_in, make_user, refusal
from sqlalchemy import event, func, select, update
from sqlalchemy.orm import Session
from test_batches import BATCHES, MAKER, body, key, make_medicine, stopped
from test_units import LOST

from app import reconcile
from app.core.hashing import shipment_reason_hash
from app.models import (
    AuditLog,
    BlockchainTransaction,
    MedicineUnit,
    Shipment,
    ShipmentItem,
)
from app.services import ledger as service

SHIPMENTS = "/api/v1/shipments"
MSP = {
    "maker": "ManufacturerMSP",
    "distributor": "DistributorMSP",
    "pharmacy": "PharmacyMSP",
    "regulator": "RegulatorMSP",
    "rival": "RivalMSP",
}
ROLE = {
    "maker": "MANUFACTURER",
    "distributor": "DISTRIBUTOR",
    "pharmacy": "PHARMACY",
    "regulator": "REGULATOR",
    "rival": "DISTRIBUTOR",
}
# The rival has no gateway.
GATEWAYS = {"RegulatorMSP", "ManufacturerMSP", "DistributorMSP", "PharmacyMSP"}
OPERATIONS = {"accept": "AcceptShipment", "reject": "RejectShipment", "cancel": "CancelShipment"}
DECIDED = {"accept": "ACCEPTED", "reject": "REJECTED", "cancel": "CANCELLED"}


@pytest.fixture
def system(live):
    """Five signed-in organisations and six committed units of the manufacturer."""
    app, fake, db = live
    users = {}
    for name in MSP:
        email = MAKER if name == "maker" else f"{name}@x.example"
        users[name] = (make_user(db, email, MSP[name], ROLE[name]), email)
    medicine_id = make_medicine(db, users["maker"][0].organisation_id).id
    org_ids = {name: user.organisation_id for name, (user, _) in users.items()}
    user_ids = {name: user.id for name, (user, _) in users.items()}
    db.rollback()
    clients = {}
    for name, (_, email) in users.items():
        clients[name] = browser(app)
        log_in(clients[name], email)
    maker = clients["maker"]
    batch_id = maker.post(BATCHES, json=body(medicine_id), headers=key()).json()["id"]
    made = maker.post(f"{BATCHES}/{batch_id}/units", json={"count": 6}, headers=key())
    unit_codes = made.json()["unitCodes"]
    before = len(fake.calls)

    class System:
        ledger, session, api = fake, db, app
        codes, client, org, user_id = unit_codes, clients, org_ids, user_ids

        def calls(self) -> list:
            """What was sent to the gateways since the set-up."""
            return fake.calls[before:]

        def ship(self, sender="maker", to="distributor", codes=None, headers=None, **more):
            request = {"toMsp": MSP[to], "unitCodes": self.codes[:2] if codes is None else codes}
            return clients[sender].post(SHIPMENTS, json=request | more, headers=headers or key())

        def shipped(self, sender="maker", to="distributor", codes=None) -> str:
            """The ID of a committed shipment."""
            response = self.ship(sender, to, codes)
            assert response.status_code == 201, response.json()
            return response.json()["id"]

        def act(self, action, shipment_id, who=None, headers=None, reason="damaged box"):
            who = who or ("maker" if action == "cancel" else "distributor")
            request = None if action == "accept" else {"reason": reason}
            return clients[who].post(
                f"{SHIPMENTS}/{shipment_id}/{action}", json=request, headers=headers or key()
            )

        def stored(self, table) -> list:
            db.rollback()
            db.expire_all()
            return db.scalars(select(table)).all()

        def shipment(self, shipment_id) -> Shipment:
            db.rollback()
            db.expire_all()
            return db.get(Shipment, uuid.UUID(shipment_id))

        def units(self, count=2) -> set:
            """(owner, status, locked) of the first units, the ones shipped by default."""
            names = {org_id: name for name, org_id in org_ids.items()}
            return {
                (names[u.owner_id_cache], u.status_cache, u.pending_tx_id is not None)
                for u in self.stored(MedicineUnit)
                if u.unit_code in self.codes[:count]
            }

        def row(self, operation) -> BlockchainTransaction:
            (row,) = [r for r in self.stored(BlockchainTransaction) if r.function_name == operation]
            return row

        def age(self) -> None:
            db.rollback()
            db.execute(
                update(BlockchainTransaction).values(created_at=func.now() - timedelta(minutes=6))
            )
            db.commit()

        def reconcile(self, answer) -> int:
            self.age()
            fake.answer = answer
            with Session(db.get_bind()) as session:
                return reconcile.reconcile(session, fake.client())

    return System()


def code_of(response) -> tuple[int, str]:
    return response.status_code, response.json().get("code")


def record(**values):
    """An "answer" for FakeLedger: the shipment as a peer holds it."""
    return lambda call: httpx.Response(200, json={"result": values, "txId": None})


MISSING = refusal(404, "NOT_FOUND")


def unrecorded(system) -> bool:
    """Nothing about a shipment was saved, and nothing was sent."""
    rows = [r for r in system.stored(BlockchainTransaction) if r.entity_type == "shipment"]
    audit = [e for e in system.stored(AuditLog) if e.action.startswith("shipment.")]
    return (
        not rows
        and not audit
        and not system.stored(Shipment)
        and not system.stored(ShipmentItem)
        and system.calls() == []
        and system.units(6) == {("maker", "REGISTERED", False)}
    )


# --- Creating ---


def test_a_committed_shipment_puts_its_units_in_transit(system):
    response = system.ship(note="  leave at the desk ")
    assert response.status_code == 201
    answer = response.json()
    row = system.row("TransferMedicine")
    assert answer == {
        "id": row.entity_id,
        "fromMsp": "ManufacturerMSP",
        "toMsp": "DistributorMSP",
        "status": "OPEN",
        "pending": False,
        "txId": row.tx_id,
        "unitCodes": sorted(system.codes[:2]),
    }
    assert (row.status, row.entity_type) == ("COMMITTED", "shipment")
    shipment = system.shipment(row.entity_id)
    assert (shipment.from_org_id, shipment.to_org_id, shipment.created_by) == (
        system.org["maker"], system.org["distributor"], system.user_id["maker"],
    )  # fmt: skip
    assert (shipment.status, shipment.note, shipment.decided_at, shipment.decision_reason) == (
        "OPEN", "leave at the desk", None, None,
    )  # fmt: skip
    assert len(system.stored(ShipmentItem)) == 2
    # The owner stays until the receiver accepts.
    assert system.units() == {("maker", "IN_TRANSIT", False)}
    (call,) = system.calls()
    assert (call.msp_id, call.operation) == ("ManufacturerMSP", "TransferMedicine")
    assert call.args == {
        "shipmentId": row.entity_id,
        "toMsp": "DistributorMSP",
        "unitIdsJson": sorted(system.codes[:2]),
    }
    (entry,) = [e for e in system.stored(AuditLog) if e.action == "shipment.create"]
    assert (entry.entity_type, entry.entity_id) == ("shipment", row.entity_id)


def test_a_refused_shipment_is_removed(system):
    system.ledger.answer = refusal(409, "INVALID_STATE")
    assert code_of(system.ship()) == (409, "INVALID_STATE")
    assert system.stored(Shipment) == [] and system.stored(ShipmentItem) == []
    assert system.units() == {("maker", "REGISTERED", False)}
    assert system.row("TransferMedicine").status == "FAILED"


def test_an_unsettled_shipment_is_open_and_pending(system):
    system.ledger.answer = LOST
    response = system.ship()
    assert response.status_code == 202
    answer = response.json()
    assert (answer["status"], answer["pending"], answer["txId"]) == ("OPEN", True, "tx-lost")
    # Stock does not yet say what the ledger may not hold.
    assert system.units() == {("maker", "REGISTERED", True)}
    shown = system.client["distributor"].get(f"{SHIPMENTS}/{answer['id']}").json()
    assert (shown["status"], shown["pending"]) == ("OPEN", True)
    (listed,) = system.client["maker"].get(SHIPMENTS).json()
    assert listed["pending"] is True
    calls = len(system.calls())
    assert code_of(system.act("accept", answer["id"])) == (409, "CHANGE_PENDING")
    assert code_of(system.act("cancel", answer["id"])) == (409, "CHANGE_PENDING")
    assert code_of(system.ship()) == (409, "CHANGE_PENDING")
    assert len(system.calls()) == calls and len(system.stored(Shipment)) == 1


@pytest.mark.parametrize("found", [True, False])
def test_reconcile_settles_a_shipment(system, found):
    system.ledger.answer = LOST
    shipment_id = system.ship().json()["id"]
    start = len(system.calls())
    assert system.reconcile(record(status="OPEN") if found else MISSING) == 0
    assert {(c.operation, c.args["shipmentId"]) for c in system.calls()[start:]} == {
        ("GetShipment", shipment_id)
    }
    assert {c.msp_id for c in system.calls()[start:]} == GATEWAYS
    if found:
        assert system.row("TransferMedicine").status == "COMMITTED"
        assert system.shipment(shipment_id).status == "OPEN"
        assert system.units() == {("maker", "IN_TRANSIT", False)}
    else:
        assert system.row("TransferMedicine").status == "FAILED"
        assert system.stored(Shipment) == [] and system.stored(ShipmentItem) == []
        assert system.units() == {("maker", "REGISTERED", False)}


@pytest.mark.parametrize(
    "request_body",
    [
        {"unitCodes": ["a", "a"]},
        {"unitCodes": []},
        {"unitCodes": [f"u{n}" for n in range(101)]},
        {"unitCodes": "a"},
        {"note": "x" * 501},
        {"note": "a\x00b"},
        {"note": " "},
        {"fromMsp": "ManufacturerMSP"},
    ],
)
def test_a_wrong_request_is_refused(system, request_body):
    request = {"toMsp": "DistributorMSP", "unitCodes": system.codes[:2]} | request_body
    response = system.client["maker"].post(SHIPMENTS, json=request, headers=key())
    assert code_of(response) == (400, "INVALID_INPUT")
    assert unrecorded(system)


def test_unknown_units_give_404_and_nothing_is_recorded(system):
    headers = key()
    response = system.ship(codes=[system.codes[0], "NOSUCHUNIT"], headers=headers)
    assert code_of(response) == (404, "NOT_FOUND")
    assert "NOSUCHUNIT" not in response.text and system.codes[0] not in response.text
    assert unrecorded(system)
    assert system.ship(headers=headers).status_code == 201  # the key stayed free


def test_an_unknown_receiver_and_the_sender_itself_are_refused(system):
    request = {"toMsp": "NobodyMSP", "unitCodes": system.codes[:1]}
    response = system.client["maker"].post(SHIPMENTS, json=request, headers=key())
    assert code_of(response) == (404, "NOT_FOUND")
    assert code_of(system.ship(to="maker")) == (400, "INVALID_INPUT")
    assert unrecorded(system)


@pytest.mark.parametrize("who", ["pharmacy", "regulator"])
def test_only_a_manufacturer_or_distributor_ships(system, who):
    assert code_of(system.ship(sender=who)) == (403, "FORBIDDEN")
    assert unrecorded(system)


@pytest.mark.parametrize(
    "answer, status, code",
    [
        (refusal(403, "NOT_OWNER"), 403, "NOT_OWNER"),
        (refusal(409, "INVALID_ROUTE"), 409, "INVALID_ROUTE"),
        (refusal(409, "RECALLED"), 409, "RECALLED"),
        (refusal(403, "ORG_NOT_APPROVED"), 403, "ORG_NOT_APPROVED"),
    ],
)
def test_the_contract_judges_owner_route_recall_and_approval(system, answer, status, code):
    system.ledger.answer = answer
    assert code_of(system.ship()) == (status, code)
    assert [c.operation for c in system.calls()] == ["TransferMedicine"]
    assert system.stored(Shipment) == []


def test_a_repeated_key_gives_the_same_shipment_and_sends_nothing(system):
    headers = key()
    first = system.ship(headers=headers)
    calls = len(system.calls())
    again = system.ship(headers=headers)
    assert (again.status_code, again.json()) == (201, first.json())
    assert len(system.calls()) == calls and len(system.stored(Shipment)) == 1
    assert code_of(system.ship(codes=system.codes[2:4], headers=headers)) == (
        409, "IDEMPOTENCY_MISMATCH",
    )  # fmt: skip


def test_a_repeated_key_still_answers_after_the_units_have_gone(system):
    headers = key()
    first = system.ship(headers=headers)
    system.act("accept", first.json()["id"])
    again = system.ship(headers=headers)
    assert again.status_code == 201
    assert (again.json()["id"], again.json()["status"]) == (first.json()["id"], "ACCEPTED")


def test_a_repeated_key_says_pending_as_the_shipment_does(system):
    """The HTTP status is of the repeated write; "pending" is of the shipment, as GET has it."""
    headers = key()
    shipment_id = system.ship(headers=headers).json()["id"]
    system.ledger.answer = LOST
    system.act("accept", shipment_id)
    again = system.ship(headers=headers)
    assert (again.status_code, again.json()["pending"]) == (201, True)
    shown = system.client["maker"].get(f"{SHIPMENTS}/{shipment_id}").json()
    assert shown["pending"] is True


# --- Packs that are not the sender's ---


def test_another_organisations_pack_is_answered_like_an_unknown_one(system):
    unknown = system.ship(codes=["NOSUCHUNIT"])
    headers = key()
    for codes in (system.codes[:1], [system.codes[0], system.codes[2]]):
        response = system.ship(sender="distributor", to="pharmacy", codes=codes, headers=headers)
        assert (response.status_code, response.json()) == (404, unknown.json())
    assert unrecorded(system)  # nothing was locked and nothing was sent
    system.ledger.answer = system.ledger.succeed
    assert system.ship(headers=headers).status_code == 201


def test_a_former_holder_cannot_touch_the_packs(system):
    system.act("accept", system.shipped())
    calls = len(system.calls())
    assert code_of(system.ship()) == (404, "NOT_FOUND")
    assert len(system.calls()) == calls
    assert system.units() == {("distributor", "AT_DISTRIBUTOR", False)}


def test_the_senders_own_pack_in_transit_goes_to_the_contract(system):
    system.shipped()
    system.ledger.answer = refusal(409, "INVALID_STATE")
    calls = len(system.calls())
    assert code_of(system.ship()) == (409, "INVALID_STATE")
    assert len(system.calls()) == calls + 1


def test_a_pack_whose_acceptance_is_unsettled_is_pending_for_the_receiver_only(system):
    shipment_id = system.shipped()
    system.ledger.answer = LOST
    system.act("accept", shipment_id)
    calls = len(system.calls())
    assert code_of(system.ship("distributor", "pharmacy")) == (409, "CHANGE_PENDING")
    # With a pack that is not arriving here, the answer says nothing about either.
    mixed = [system.codes[0], system.codes[2]]
    assert code_of(system.ship("distributor", "pharmacy", codes=mixed)) == (404, "NOT_FOUND")
    other = system.ship("rival", "pharmacy")
    assert code_of(other) == (404, "NOT_FOUND")
    assert len(system.calls()) == calls


def test_a_pack_on_its_way_is_unknown_to_the_receiver(system):
    system.shipped()
    assert code_of(system.ship("distributor", "pharmacy")) == (404, "NOT_FOUND")


# --- Accepting, rejecting and cancelling ---


def test_units_move_from_manufacturer_to_distributor_to_pharmacy(system):
    first = system.shipped()
    response = system.act("accept", first)
    assert response.status_code == 200
    row = system.row("AcceptShipment")
    assert response.json() == {
        "id": first,
        "fromMsp": "ManufacturerMSP",
        "toMsp": "DistributorMSP",
        "status": "ACCEPTED",
        "pending": False,
        "txId": row.tx_id,
        "unitCodes": sorted(system.codes[:2]),
    }
    assert system.shipment(first).decided_at is not None
    assert system.units() == {("distributor", "AT_DISTRIBUTOR", False)}
    assert (system.calls()[-1].msp_id, system.calls()[-1].args) == (
        "DistributorMSP", {"shipmentId": first},
    )  # fmt: skip
    synced = {u.synced_at for u in system.stored(MedicineUnit) if u.unit_code in system.codes[:2]}

    second = system.shipped("distributor", "pharmacy")
    assert system.units() == {("distributor", "IN_TRANSIT", False)}
    assert system.act("accept", second, who="pharmacy").status_code == 200
    assert system.units() == {("pharmacy", "AT_PHARMACY", False)}
    later = {u.synced_at for u in system.stored(MedicineUnit) if u.unit_code in system.codes[:2]}
    assert min(later) > max(synced)


def from_distributor(system) -> str:
    system.act("accept", system.shipped())
    return system.shipped("distributor", "pharmacy")


@pytest.mark.parametrize("action", ["reject", "cancel"])
@pytest.mark.parametrize(
    "sender, state", [("maker", "REGISTERED"), ("distributor", "AT_DISTRIBUTOR")]
)
def test_rejected_and_cancelled_units_return_to_the_sender(system, action, sender, state):
    receiver = "distributor" if sender == "maker" else "pharmacy"
    shipment_id = system.shipped() if sender == "maker" else from_distributor(system)
    who = receiver if action == "reject" else sender
    response = system.act(action, shipment_id, who=who, reason="  cold chain broke ")
    assert (response.status_code, response.json()["status"]) == (200, DECIDED[action])
    assert system.units() == {(sender, state, False)}
    shipment = system.shipment(shipment_id)
    assert (shipment.status, shipment.decision_reason) == (DECIDED[action], "cold chain broke")
    assert shipment.decided_at is not None
    assert system.calls()[-1].args == {
        "shipmentId": shipment_id,
        "reasonHash": shipment_reason_hash(uuid.UUID(shipment_id), "cold chain broke"),
    }


@pytest.mark.parametrize("action", ["accept", "reject", "cancel"])
def test_a_refused_decision_changes_nothing(system, action):
    shipment_id = system.shipped()
    system.ledger.answer = refusal(409, "RECALLED")
    assert code_of(system.act(action, shipment_id)) == (409, "RECALLED")
    shipment = system.shipment(shipment_id)
    assert (shipment.status, shipment.decision_reason, shipment.decided_at) == ("OPEN", None, None)
    assert system.units() == {("maker", "IN_TRANSIT", False)}


@pytest.mark.parametrize("action", ["accept", "reject", "cancel"])
def test_an_unsettled_decision_keeps_the_old_state(system, action):
    shipment_id = system.shipped()
    system.ledger.answer = LOST
    response = system.act(action, shipment_id)
    assert response.status_code == 202
    answer = response.json()
    assert (answer["status"], answer["pending"]) == ("OPEN", True)
    assert system.units() == {("maker", "IN_TRANSIT", True)}
    other = "cancel" if action != "cancel" else "accept"
    assert code_of(system.act(other, shipment_id)) == (409, "CHANGE_PENDING")
    reason = None if action == "accept" else "damaged box"
    assert system.shipment(shipment_id).decision_reason == reason


def held(system, action, shipment_id):
    """What a peer holds once this decision has been made."""
    if action == "accept":
        return record(status="ACCEPTED", reasonHash="")
    reason = shipment_reason_hash(uuid.UUID(shipment_id), "damaged box")
    return record(status=DECIDED[action], reasonHash=reason)


@pytest.mark.parametrize("action", ["accept", "reject", "cancel"])
def test_reconcile_applies_a_decision_the_ledger_holds(system, action):
    shipment_id = system.shipped()
    system.ledger.answer = LOST
    system.act(action, shipment_id)
    start = len(system.calls())
    assert system.reconcile(held(system, action, shipment_id)) == 0
    assert {(c.operation, c.args["shipmentId"]) for c in system.calls()[start:]} == {
        ("GetShipment", shipment_id)
    }
    assert system.row(OPERATIONS[action]).status == "COMMITTED"
    assert system.shipment(shipment_id).status == DECIDED[action]
    owner, state = {
        "accept": ("distributor", "AT_DISTRIBUTOR"),
        "reject": ("maker", "REGISTERED"),
        "cancel": ("maker", "REGISTERED"),
    }[action]
    assert system.units() == {(owner, state, False)}


@pytest.mark.parametrize(
    "action, on_peers",
    [
        ("accept", {"status": "OPEN", "reasonHash": ""}),
        ("accept", {"status": "CANCELLED", "reasonHash": "0" * 64}),
        ("reject", {"status": "OPEN", "reasonHash": ""}),
        ("reject", {"status": "REJECTED", "reasonHash": "0" * 64}),
        ("cancel", {"status": "ACCEPTED", "reasonHash": ""}),
        ("cancel", {"status": "CANCELLED", "reasonHash": "0" * 64}),
    ],
)
def test_reconcile_drops_a_decision_the_ledger_does_not_hold(system, action, on_peers):
    shipment_id = system.shipped()
    system.ledger.answer = LOST
    system.act(action, shipment_id)
    assert system.reconcile(record(**on_peers)) == 0
    row = system.row(OPERATIONS[action])
    assert (row.status, row.error_code) == ("FAILED", "NOT_ON_LEDGER")
    shipment = system.shipment(shipment_id)
    assert (shipment.status, shipment.decision_reason) == ("OPEN", None)
    assert system.units() == {("maker", "IN_TRANSIT", False)}


def test_a_decision_is_not_judged_from_a_missing_shipment(system, capsys):
    """NOT_FOUND says nothing: the shipment's creation is committed, so that peer is behind."""
    shipment_id = system.shipped()
    system.ledger.answer = LOST
    system.act("accept", shipment_id)
    assert system.reconcile(MISSING) == 1
    assert "still PENDING" in capsys.readouterr().out
    assert system.row("AcceptShipment").status == "PENDING"
    assert system.units() == {("maker", "IN_TRANSIT", True)}

    accepted = held(system, "accept", shipment_id)
    assert (
        system.reconcile(
            lambda call: MISSING(call) if call.msp_id == "RegulatorMSP" else accepted(call)
        )
        == 0
    )
    assert system.row("AcceptShipment").status == "COMMITTED"


@pytest.mark.parametrize(
    "first, second",
    [("accept", "accept"), ("accept", "reject"), ("reject", "cancel"), ("cancel", "accept")],
)
def test_a_decided_shipment_is_refused_and_nothing_is_recorded(system, first, second):
    shipment_id = system.shipped()
    system.act(first, shipment_id, reason="first reason")
    if first == "accept":
        system.shipped("distributor", "pharmacy")  # the units have moved on since
    before = system.units()
    calls, rows = len(system.calls()), len(system.stored(BlockchainTransaction))
    headers = key()
    response = system.act(second, shipment_id, headers=headers, reason="second")
    assert code_of(response) == (409, "INVALID_STATE")
    assert len(system.calls()) == calls and len(system.stored(BlockchainTransaction)) == rows
    assert system.units() == before
    shipment = system.shipment(shipment_id)
    assert shipment.status == DECIDED[first]
    assert shipment.decision_reason == (None if first == "accept" else "first reason")
    # The key stayed free.
    assert system.ship(codes=system.codes[2:4], headers=headers).status_code == 201


def test_who_may_act_is_judged_before_the_shipment_is_decided(system):
    shipment_id = system.shipped()
    system.act("accept", shipment_id)
    assert code_of(system.act("accept", shipment_id, who="maker")) == (403, "FORBIDDEN")
    assert code_of(system.act("accept", shipment_id, who="rival")) == (404, "NOT_FOUND")


def pending_row(system, action, shipment_id) -> None:
    """A write about a decided shipment with an unknown outcome. The API records none, so
    this is made by hand for the safeguard of reconcile."""
    system.session.rollback()
    system.session.add(
        BlockchainTransaction(
            function_name=OPERATIONS[action],
            entity_type="shipment",
            entity_id=shipment_id,
            idempotency_key=uuid.uuid4(),
            request_hash="0" * 64,
            status="PENDING",
        )
    )
    system.session.commit()


def test_reconcile_never_commits_a_second_decision(system):
    shipment_id = system.shipped()
    system.act("accept", shipment_id)
    system.shipped("distributor", "pharmacy")
    before = system.units()
    pending_row(system, "accept", shipment_id)
    assert system.reconcile(held(system, "accept", shipment_id)) == 0
    rows = [r for r in system.stored(BlockchainTransaction) if r.function_name == "AcceptShipment"]
    assert sorted((r.status, r.error_code) for r in rows) == [
        ("COMMITTED", None), ("FAILED", "NOT_ON_LEDGER"),
    ]  # fmt: skip
    assert system.units() == before


def test_a_ledger_that_shows_a_decided_shipment_as_open_is_reported(system, capsys):
    shipment_id = system.shipped()
    system.act("accept", shipment_id)
    pending_row(system, "accept", shipment_id)
    assert system.reconcile(record(status="OPEN", reasonHash="")) == 1
    assert "MISMATCH" in capsys.readouterr().out


def test_a_reject_dropped_by_the_safeguard_keeps_the_first_reason(system):
    shipment_id = system.shipped()
    system.act("reject", shipment_id, reason="first reason")
    pending_row(system, "reject", shipment_id)
    assert system.reconcile(held(system, "reject", shipment_id)) == 0
    shipment = system.shipment(shipment_id)
    assert (shipment.status, shipment.decision_reason) == ("REJECTED", "first reason")


@pytest.mark.parametrize("action", ["accept", "reject", "cancel"])
def test_one_peer_that_shows_the_decision_outweighs_those_still_open(system, action):
    shipment_id = system.shipped()
    system.ledger.answer = LOST
    system.act(action, shipment_id)
    decided = held(system, action, shipment_id)
    behind = record(status="OPEN", reasonHash="")
    assert (
        system.reconcile(
            lambda call: decided(call) if call.msp_id == "PharmacyMSP" else behind(call)
        )
        == 0
    )
    assert system.row(OPERATIONS[action]).status == "COMMITTED"
    assert system.shipment(shipment_id).status == DECIDED[action]


def test_the_regulator_alone_does_not_drop_a_decision(system):
    shipment_id = system.shipped()
    system.ledger.answer = LOST
    system.act("accept", shipment_id)
    behind = record(status="OPEN", reasonHash="")
    assert (
        system.reconcile(
            lambda call: behind(call) if call.msp_id == "RegulatorMSP" else stopped(call)
        )
        == 1
    )
    assert system.row("AcceptShipment").status == "PENDING"
    assert system.units() == {("maker", "IN_TRANSIT", True)}


@pytest.mark.parametrize("action", ["reject", "cancel"])
def test_a_decision_whose_reason_is_not_stored_is_left_unsettled(system, capsys, action):
    shipment_id = system.shipped()
    system.ledger.answer = LOST
    system.act(action, shipment_id)
    system.session.rollback()
    system.session.execute(update(Shipment).values(decision_reason=None))
    system.session.commit()
    assert system.reconcile(held(system, action, shipment_id)) == 1
    assert "still PENDING" in capsys.readouterr().out
    assert system.row(OPERATIONS[action]).status == "PENDING"
    assert system.shipment(shipment_id).status == "OPEN"


@pytest.mark.parametrize("action", ["accept", "reject", "cancel"])
def test_each_decision_is_in_the_audit_log(system, action):
    shipment_id = system.shipped()
    assert system.act(action, shipment_id).status_code == 200
    (entry,) = [e for e in system.stored(AuditLog) if e.action == f"shipment.{action}"]
    who = "maker" if action == "cancel" else "distributor"
    assert (entry.user_id, entry.entity_type, entry.entity_id) == (
        system.user_id[who], "shipment", shipment_id,
    )  # fmt: skip


# --- Notes and reasons ---


def test_line_breaks_are_kept_as_line_feeds(system):
    shipment_id = system.ship(note="one\r\ntwo\rthree\nfour\r\n").json()["id"]
    assert system.shipment(shipment_id).note == "one\ntwo\nthree\nfour"
    system.act("reject", shipment_id, reason="seal broken\r\nbox wet")
    assert system.shipment(shipment_id).decision_reason == "seal broken\nbox wet"
    # The hash covers the text as it is stored.
    assert system.calls()[-1].args["reasonHash"] == shipment_reason_hash(
        uuid.UUID(shipment_id), "seal broken\nbox wet"
    )


def test_the_length_of_a_text_is_counted_after_its_line_breaks(system):
    assert system.ship(note="\r\n".join("x" * 250)).status_code == 201


@pytest.mark.parametrize(
    "request_body",
    [{}, {"reason": " "}, {"reason": "x" * 501}, {"reason": "a\tb"}, {"reason": "\r\n"}],
)
def test_a_wrong_reason_is_refused(system, request_body):
    shipment_id = system.shipped()
    start = len(system.calls())
    for action, who in [("reject", "distributor"), ("cancel", "maker")]:
        response = system.client[who].post(
            f"{SHIPMENTS}/{shipment_id}/{action}", json=request_body, headers=key()
        )
        assert code_of(response) == (400, "INVALID_INPUT")
    assert len(system.calls()) == start


def test_a_repeated_key_of_a_decision_sends_nothing(system):
    shipment_id = system.shipped()
    headers = key()
    first = system.act("reject", shipment_id, headers=headers)
    calls = len(system.calls())
    again = system.act("reject", shipment_id, headers=headers)
    assert (again.status_code, again.json()) == (200, first.json())
    assert len(system.calls()) == calls


# --- Who may see and do what ---


@pytest.mark.parametrize("who", ["pharmacy", "rival"])
def test_for_an_outsider_a_shipment_does_not_exist(system, who):
    shipment_id = system.shipped()
    start = len(system.calls())
    assert code_of(system.client[who].get(f"{SHIPMENTS}/{shipment_id}")) == (404, "NOT_FOUND")
    for action in OPERATIONS:
        assert code_of(system.act(action, shipment_id, who=who)) == (404, "NOT_FOUND")
    assert code_of(system.act("accept", uuid.uuid4())) == (404, "NOT_FOUND")
    assert system.client[who].get(SHIPMENTS).json() == []
    assert len(system.calls()) == start
    assert system.units() == {("maker", "IN_TRANSIT", False)}


@pytest.mark.parametrize(
    "action, who",
    [
        ("accept", "maker"),
        ("reject", "maker"),
        ("cancel", "distributor"),
        ("accept", "regulator"),
        ("reject", "regulator"),
        ("cancel", "regulator"),
    ],
)
def test_only_the_receiver_answers_and_only_the_sender_cancels(system, action, who):
    shipment_id = system.shipped()
    start = len(system.calls())
    assert code_of(system.act(action, shipment_id, who=who)) == (403, "FORBIDDEN")
    assert len(system.calls()) == start


@pytest.mark.parametrize("who", ["maker", "distributor", "regulator"])
def test_the_parties_and_the_regulator_read_a_shipment(system, who):
    shipment_id = system.shipped()
    system.act("reject", shipment_id)
    shown = system.client[who].get(f"{SHIPMENTS}/{shipment_id}").json()
    shipment = system.shipment(shipment_id)
    assert shown == {
        "id": shipment_id,
        "fromMsp": "ManufacturerMSP",
        "toMsp": "DistributorMSP",
        "status": "REJECTED",
        "pending": False,
        "note": None,
        "decisionReason": "damaged box",
        "createdAt": shown["createdAt"],
        "decidedAt": shown["decidedAt"],
        "unitCodes": sorted(system.codes[:2]),
    }
    assert shown["createdAt"] and shown["decidedAt"] and shipment.decided_at
    (listed,) = system.client[who].get(SHIPMENTS).json()
    assert listed == {k: v for k, v in shown.items() if k != "unitCodes"}


def test_the_list_is_newest_first_filtered_and_paged(system):
    first = system.shipped(codes=system.codes[:2])
    system.act("accept", first)
    second = system.shipped("distributor", "pharmacy", codes=system.codes[:2])
    third = system.shipped(codes=system.codes[2:4])

    def ids(who, query=""):
        response = system.client[who].get(SHIPMENTS + query)
        assert response.status_code == 200, response.json()
        return [each["id"] for each in response.json()]

    assert ids("distributor") == ids("regulator") == [third, second, first]
    assert ids("maker") == [third, first]
    assert ids("pharmacy") == [second]
    assert ids("distributor", "?direction=in") == [third, first]
    assert ids("distributor", "?direction=out") == [second]
    assert ids("maker", "?direction=in") == []
    assert ids("distributor", "?status=OPEN") == [third, second]
    assert ids("distributor", "?direction=in&status=ACCEPTED") == [first]
    assert ids("regulator", "?limit=1&offset=1") == [second]
    # The regulator is neither sender nor receiver of anything.
    response = system.client["regulator"].get(f"{SHIPMENTS}?direction=in")
    assert code_of(response) == (400, "INVALID_INPUT")
    for query in ["?direction=both", "?status=open", "?limit=101"]:
        assert code_of(system.client["maker"].get(SHIPMENTS + query)) == (400, "INVALID_INPUT")


def test_shipments_of_one_moment_are_paged_each_once(system):
    made = [system.shipped(codes=[code]) for code in system.codes[:3]]
    system.session.rollback()
    system.session.execute(update(Shipment).values(created_at=func.now()))
    system.session.commit()
    pages = [system.client["maker"].get(f"{SHIPMENTS}?limit=1&offset={n}").json() for n in range(3)]
    assert [page[0]["id"] for page in pages] == sorted(made, key=uuid.UUID, reverse=True)


def test_a_list_asks_the_database_no_more_for_more_shipments(system):
    statements = []

    def count(*args):
        statements.append(args[2])

    def asked() -> int:
        statements.clear()
        engine = system.session.get_bind()
        event.listen(engine, "before_cursor_execute", count)
        try:
            assert system.client["maker"].get(SHIPMENTS).status_code == 200
        finally:
            event.remove(engine, "before_cursor_execute", count)
        return len(statements)

    system.shipped(codes=system.codes[:1])
    one = asked()
    system.shipped(codes=system.codes[1:2])
    system.shipped(codes=system.codes[2:3])
    assert asked() == one


# --- At the same moment ---


def together(monkeypatch):
    """Both requests have passed their checks before either takes the units."""
    barrier, take = threading.Barrier(2, timeout=10), service.take

    def take_together(*args):
        barrier.wait()
        take(*args)

    monkeypatch.setattr(service, "take", take_together)


def one_loses(system, requests) -> list:
    """Both at once. The ledger answers only when one has returned, so that the other cannot
    settle first and change what the loser is told."""
    returned = threading.Event()

    def held_back(call):
        assert returned.wait(10)
        return system.ledger.succeed(call)

    system.ledger.answer = held_back
    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(request) for request in requests]
        wait(futures, timeout=10, return_when=FIRST_COMPLETED)
        returned.set()
    return [future.result() for future in futures]


def test_accept_and_cancel_at_the_same_moment_give_one_success(system, monkeypatch):
    shipment_id = system.shipped()
    start = len(system.calls())
    together(monkeypatch)
    answers = one_loses(
        system, [partial(system.act, action, shipment_id) for action in ("accept", "cancel")]
    )
    assert sorted(a.status_code for a in answers) == [200, 409]
    (refused,) = [a for a in answers if a.status_code == 409]
    assert refused.json()["code"] == "CHANGE_PENDING"
    assert len(system.calls()) == start + 1
    won = "ACCEPTED" if answers[0].status_code == 200 else "CANCELLED"
    shipment = system.shipment(shipment_id)
    assert shipment.status == won
    assert shipment.decision_reason == (None if won == "ACCEPTED" else "damaged box")


def before_the_units_are_taken(monkeypatch, event):
    """Runs event once, after the next request has read the shipment."""
    take, done = service.take, []

    def late_take(*args):
        if not done:
            done.append(True)
            event()
        take(*args)

    monkeypatch.setattr(service, "take", late_take)


def test_a_cancel_that_read_the_shipment_before_an_accept_settled(system, monkeypatch):
    """It takes the units afterwards, reads the shipment again and sends nothing."""
    shipment_id = system.shipped()
    sent = []

    def accept_first():
        assert system.act("accept", shipment_id).status_code == 200
        sent.append(len(system.calls()))

    before_the_units_are_taken(monkeypatch, accept_first)
    assert code_of(system.act("cancel", shipment_id)) == (409, "INVALID_STATE")
    assert [len(system.calls())] == sent
    shipment = system.shipment(shipment_id)
    assert (shipment.status, shipment.decision_reason) == ("ACCEPTED", None)
    assert system.units() == {("distributor", "AT_DISTRIBUTOR", False)}


def test_a_pack_that_changes_owner_before_it_is_taken_is_unknown(system, monkeypatch):
    """The receiver's acceptance settles after the sender has read the pack as its own."""
    shipment_id = system.shipped()
    sent = []

    def accept_first():
        assert system.act("accept", shipment_id).status_code == 200
        sent.append(len(system.calls()))

    before_the_units_are_taken(monkeypatch, accept_first)
    headers = key()
    assert code_of(system.ship(to="rival", headers=headers)) == (404, "NOT_FOUND")
    assert [len(system.calls())] == sent
    assert system.units() == {("distributor", "AT_DISTRIBUTOR", False)}
    assert len(system.stored(Shipment)) == 1
    # The key stayed free.
    assert system.ship(codes=system.codes[2:4], headers=headers).status_code == 201


def test_a_shipment_removed_before_its_units_are_taken_is_not_sent(system, monkeypatch):
    system.ledger.answer = LOST
    shipment_id = system.ship().json()["id"]
    sent = []

    def removed():
        assert system.reconcile(MISSING) == 0
        sent.append(len(system.calls()))

    before_the_units_are_taken(monkeypatch, removed)
    assert code_of(system.act("accept", shipment_id)) == (404, "NOT_FOUND")
    assert [len(system.calls())] == sent
    assert system.units() == {("maker", "REGISTERED", False)}


def test_two_shipments_of_one_unit_at_the_same_moment(system, monkeypatch):
    together(monkeypatch)
    start = len(system.calls())
    answers = one_loses(system, [partial(system.ship, to=to) for to in ("distributor", "rival")])
    assert sorted(code_of(a) for a in answers) == [(201, None), (409, "CHANGE_PENDING")]
    assert len(system.stored(Shipment)) == 1 and len(system.calls()) == start + 1
