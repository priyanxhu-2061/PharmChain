"""Asking for the recall of a batch, and approving or rejecting it."""

import uuid
from functools import partial

import pytest
from conftest import browser, log_in, make_user, refusal, statements_run
from sqlalchemy import func, select, update
from test_batches import BATCHES, body, key, make_medicine
from test_shipments import (  # noqa: F401 (the fixture)
    GATEWAYS,
    MISSING,
    code_of,
    one_loses,
    record,
    system,
    together,
)
from test_units import LOST

from app.core.hashing import recall_reason_hash
from app.models import AuditLog, BlockchainTransaction, MedicineBatch, Recall
from app.services import ledger as service

RECALLS = "/api/v1/recalls"
OTHER = "clerk@other.medishield.example"
REASON = "glass in two packs"
OPERATIONS = {"approve": "ApproveRecall", "reject": "RejectRecall"}
DECIDED = {"approve": "APPROVED", "reject": "REJECTED"}


@pytest.fixture
def recalls(system):  # noqa: F811
    """The system of test_shipments with a second manufacturer, and helpers for recalls."""
    db = system.session
    make_user(db, OTHER, "OtherMSP", "MANUFACTURER")
    db.rollback()
    system.client["other"] = browser(system.api)
    log_in(system.client["other"], OTHER)

    class Recalls:
        def __getattr__(self, name):
            return getattr(system, name)

        def batch_id(self) -> str:
            db.rollback()
            return str(db.scalars(select(MedicineBatch.id)).first())

        def request(self, who="maker", batch_id=None, headers=None, reason=REASON):
            sent = {"batchId": batch_id or self.batch_id(), "reason": reason}
            return system.client[who].post(RECALLS, json=sent, headers=headers or key())

        def requested(self, who="maker") -> str:
            """The ID of a committed request."""
            response = self.request(who)
            assert response.status_code == 201, response.json()
            return response.json()["id"]

        def decide(self, action, recall_id, who="regulator", headers=None, reason="not a fault"):
            sent = None if action == "approve" else {"reason": reason}
            return system.client[who].post(
                f"{RECALLS}/{recall_id}/{action}", json=sent, headers=headers or key()
            )

        def recall(self, recall_id) -> Recall:
            db.rollback()
            db.expire_all()
            return db.get(Recall, uuid.UUID(recall_id))

        def ids(self, who, query="") -> list:
            response = system.client[who].get(RECALLS + query)
            assert response.status_code == 200, response.json()
            return [each["id"] for each in response.json()]

        def batch(self) -> dict:
            """The batch as its manufacturer sees it."""
            return system.client["maker"].get(f"{BATCHES}/{self.batch_id()}").json()

        def locked(self) -> bool:
            db.rollback()
            db.expire_all()
            return db.scalars(select(MedicineBatch)).first().pending_tx_id is not None

    return Recalls()


def unrecorded(recalls) -> bool:
    """Nothing about a recall was saved, and nothing was sent."""
    rows = [r for r in recalls.stored(BlockchainTransaction) if r.entity_type == "recall"]
    audit = [e for e in recalls.stored(AuditLog) if e.action.startswith("recall.")]
    return (
        not rows
        and not audit
        and not recalls.stored(Recall)
        and recalls.calls() == []
        and not recalls.locked()
    )


def held(recalls, action, recall_id, reason="not a fault"):
    """What a peer holds once this decision has been made."""
    hashed = "" if action == "approve" else recall_reason_hash(uuid.UUID(recall_id), reason)
    return record(status=DECIDED[action], rejectionReasonHash=hashed)


def requested_on_ledger(recalls, recall_id, **changes):
    """What a peer holds of a request, which may have been decided since."""
    stored = {
        "status": "OPEN",
        "batchId": recalls.batch_id(),
        "reasonHash": recall_reason_hash(uuid.UUID(recall_id), REASON),
    }
    return record(**stored | changes)


# --- Requesting ---


@pytest.mark.parametrize("who", ["maker", "regulator"])
def test_a_committed_request_is_open_and_the_ledger_got_the_reason_hash(recalls, who):
    response = recalls.request(who, reason="  glass in two packs ")
    assert response.status_code == 201
    row = recalls.row("RequestRecall")
    assert response.json() == {
        "id": row.entity_id,
        "batchId": recalls.batch_id(),
        "requestedBy": {"maker": "ManufacturerMSP", "regulator": "RegulatorMSP"}[who],
        "status": "OPEN",
        "pending": False,
        "txId": row.tx_id,
    }
    assert (row.status, row.entity_type) == ("COMMITTED", "recall")
    recall = recalls.recall(row.entity_id)
    assert (recall.requested_by_org, recall.requested_by) == (
        recalls.org[who], recalls.user_id[who],
    )  # fmt: skip
    assert (recall.status, recall.reason, recall.decision_reason, recall.decided_at) == (
        "OPEN", REASON, None, None,
    )  # fmt: skip
    (call,) = recalls.calls()
    assert (call.msp_id, call.operation) == (response.json()["requestedBy"], "RequestRecall")
    assert call.args == {
        "recallId": row.entity_id,
        "batchId": recalls.batch_id(),
        "reasonHash": recall_reason_hash(uuid.UUID(row.entity_id), REASON),
    }
    (entry,) = [e for e in recalls.stored(AuditLog) if e.action == "recall.request"]
    assert (entry.user_id, entry.entity_type, entry.entity_id) == (
        recalls.user_id[who], "recall", row.entity_id,
    )  # fmt: skip
    assert not recalls.locked()


def test_a_refused_request_leaves_no_recall(recalls):
    recalls.ledger.answer = refusal(409, "INVALID_STATE")
    assert code_of(recalls.request()) == (409, "INVALID_STATE")
    assert recalls.stored(Recall) == [] and not recalls.locked()
    assert recalls.row("RequestRecall").status == "FAILED"
    recalls.ledger.answer = recalls.ledger.succeed
    assert recalls.request().status_code == 201


def test_a_manufacturer_names_only_its_own_batch(recalls):
    headers = key()
    other = recalls.request("other", headers=headers)
    unknown = recalls.request("maker", batch_id=str(uuid.uuid4()))
    assert code_of(other) == (404, "NOT_FOUND")
    assert other.json() == unknown.json()
    assert code_of(recalls.request("regulator", batch_id=str(uuid.uuid4()))) == (404, "NOT_FOUND")
    assert unrecorded(recalls)


@pytest.mark.parametrize("who", ["distributor", "pharmacy"])
def test_distributors_and_pharmacies_write_no_recall(recalls, who):
    recall_id = recalls.requested()
    calls = len(recalls.calls())
    for response in [
        recalls.request(who),
        recalls.decide("approve", recall_id, who=who),
        recalls.decide("reject", recall_id, who=who),
    ]:
        assert code_of(response) == (403, "FORBIDDEN")
    assert len(recalls.calls()) == calls


@pytest.mark.parametrize(
    "request_body",
    [
        {},
        {"reason": " "},
        {"reason": "x" * 501},
        {"reason": "a\x00b"},
        {"batchId": "no"},
        {"reason": "r", "requestedBy": "RegulatorMSP"},
    ],
)
def test_a_wrong_request_is_refused(recalls, request_body):
    sent = {"batchId": recalls.batch_id()} | request_body
    response = recalls.client["maker"].post(RECALLS, json=sent, headers=key())
    assert code_of(response) == (400, "INVALID_INPUT")
    assert unrecorded(recalls)


def test_an_unsettled_batch_takes_no_request(recalls):
    recalls.ledger.answer = LOST
    medicine_id = str(recalls.stored(MedicineBatch)[0].medicine_id)
    new = recalls.client["maker"].post(BATCHES, json=body(medicine_id, "B-2"), headers=key())
    assert new.status_code == 202
    start = len(recalls.calls())
    headers = key()
    refused = recalls.request(batch_id=new.json()["id"], headers=headers)
    assert code_of(refused) == (409, "CHANGE_PENDING")
    assert len(recalls.calls()) == start and recalls.stored(Recall) == []


def test_an_unsettled_request_locks_its_batch(recalls):
    recalls.ledger.answer = LOST
    response = recalls.request()
    assert response.status_code == 202
    answer = response.json()
    assert (answer["status"], answer["pending"], answer["txId"]) == ("OPEN", True, "tx-lost")
    assert recalls.locked()
    calls = len(recalls.calls())
    # Nothing is known yet, so a new request is not told that the batch has a recall.
    assert code_of(recalls.request("regulator")) == (409, "CHANGE_PENDING")
    for action in OPERATIONS:
        assert code_of(recalls.decide(action, answer["id"])) == (409, "CHANGE_PENDING")
    assert len(recalls.calls()) == calls and len(recalls.stored(Recall)) == 1
    (listed,) = recalls.client["maker"].get(RECALLS).json()
    assert listed["pending"] is True
    # The batch is registered. Only the request is not known to be on the ledger.
    assert (recalls.batch()["status"], recalls.batch()["recallStatus"]) == ("COMMITTED", "NONE")


@pytest.mark.parametrize("decision", [None, "approve"])
def test_a_batch_with_an_open_or_approved_recall_takes_no_other(recalls, decision):
    recall_id = recalls.requested()
    if decision:
        assert recalls.decide(decision, recall_id).status_code == 200
    calls, rows = len(recalls.calls()), len(recalls.stored(BlockchainTransaction))
    headers = key()
    assert code_of(recalls.request("regulator", headers=headers)) == (409, "INVALID_STATE")
    assert len(recalls.calls()) == calls and len(recalls.stored(BlockchainTransaction)) == rows
    assert not recalls.locked()


def test_a_rejected_recall_can_be_followed_by_a_new_one(recalls):
    first = recalls.requested()
    assert recalls.decide("reject", first).status_code == 200
    second = recalls.requested()
    assert second != first and recalls.ids("maker") == [second, first]


def before_the_batch_is_taken(monkeypatch, event):
    """Runs event once, after the next request has made its first checks."""
    take, done = service.take, []

    def late_take(*args):
        if not done:
            done.append(True)
            event()
        take(*args)

    monkeypatch.setattr(service, "take", late_take)


def test_a_request_that_loses_the_batch_to_another_before_taking_it_sends_nothing(
    recalls, monkeypatch
):
    sent = []

    def other_first():
        assert recalls.request("regulator").status_code == 201
        sent.append(len(recalls.calls()))

    before_the_batch_is_taken(monkeypatch, other_first)
    assert code_of(recalls.request()) == (409, "INVALID_STATE")
    assert [len(recalls.calls())] == sent and len(recalls.stored(Recall)) == 1


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_a_decision_that_read_the_recall_before_another_settled(recalls, monkeypatch, action):
    recall_id = recalls.requested()
    sent = []

    def approve_first():
        assert recalls.decide("approve", recall_id).status_code == 200
        sent.append(len(recalls.calls()))

    before_the_batch_is_taken(monkeypatch, approve_first)
    assert code_of(recalls.decide(action, recall_id)) == (409, "INVALID_STATE")
    assert [len(recalls.calls())] == sent
    recall = recalls.recall(recall_id)
    assert (recall.status, recall.decision_reason) == ("APPROVED", None)


def test_a_repeated_key_gives_the_same_recall_and_sends_nothing(recalls):
    headers = key()
    first = recalls.request(headers=headers)
    calls = len(recalls.calls())
    again = recalls.request(headers=headers)
    assert (again.status_code, again.json()) == (201, first.json())
    assert len(recalls.calls()) == calls and len(recalls.stored(Recall)) == 1
    assert code_of(recalls.request(headers=headers, reason="other")) == (
        409, "IDEMPOTENCY_MISMATCH",
    )  # fmt: skip
    # Still the recorded answer once the recall is decided, which a new request would not get.
    recalls.decide("approve", first.json()["id"])
    late = recalls.request(headers=headers)
    assert (late.status_code, late.json()["status"]) == (201, "APPROVED")


@pytest.mark.parametrize("found", [True, False])
def test_reconcile_settles_a_request(recalls, found):
    recalls.ledger.answer = LOST
    recall_id = recalls.request().json()["id"]
    start = len(recalls.calls())
    answer = requested_on_ledger(recalls, recall_id) if found else MISSING
    assert recalls.reconcile(answer) == 0
    assert {(c.operation, c.args["recallId"]) for c in recalls.calls()[start:]} == {
        ("GetRecall", recall_id)
    }
    assert {c.msp_id for c in recalls.calls()[start:]} == GATEWAYS
    assert not recalls.locked()
    if found:
        assert recalls.row("RequestRecall").status == "COMMITTED"
        assert recalls.recall(recall_id).status == "OPEN"
        assert recalls.batch()["recallStatus"] == "REQUESTED"
    else:
        assert recalls.row("RequestRecall").status == "FAILED"
        assert recalls.stored(Recall) == []
        assert recalls.batch()["recallStatus"] == "NONE"


@pytest.mark.parametrize("status", ["APPROVED", "REJECTED"])
def test_a_request_that_was_decided_since_is_still_found(recalls, status):
    recalls.ledger.answer = LOST
    recall_id = recalls.request().json()["id"]
    assert recalls.reconcile(requested_on_ledger(recalls, recall_id, status=status)) == 0
    assert recalls.row("RequestRecall").status == "COMMITTED"


@pytest.mark.parametrize(
    "change", [{"reasonHash": "0" * 64}, {"batchId": str(uuid.uuid4())}], ids=["reason", "batch"]
)
def test_a_request_that_the_ledger_holds_otherwise_is_reported(recalls, capsys, change):
    recalls.ledger.answer = LOST
    recall_id = recalls.request().json()["id"]
    assert recalls.reconcile(requested_on_ledger(recalls, recall_id, **change)) == 1
    assert "MISMATCH" in capsys.readouterr().out
    assert recalls.row("RequestRecall").status == "PENDING" and recalls.locked()


# --- Deciding ---


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_the_regulator_decides(recalls, action):
    recall_id = recalls.requested()
    response = recalls.decide(action, recall_id, reason="  not a fault ")
    assert response.status_code == 200
    row = recalls.row(OPERATIONS[action])
    assert response.json() == {
        "id": recall_id,
        "batchId": recalls.batch_id(),
        "requestedBy": "ManufacturerMSP",
        "status": DECIDED[action],
        "pending": False,
        "txId": row.tx_id,
    }
    recall = recalls.recall(recall_id)
    assert (recall.status, recall.reason) == (DECIDED[action], REASON)
    assert recall.decided_at is not None
    expected = {"recallId": recall_id}
    if action == "reject":
        expected["reasonHash"] = recall_reason_hash(uuid.UUID(recall_id), "not a fault")
    assert recall.decision_reason == (None if action == "approve" else "not a fault")
    assert (recalls.calls()[-1].msp_id, recalls.calls()[-1].args) == ("RegulatorMSP", expected)
    (entry,) = [e for e in recalls.stored(AuditLog) if e.action == f"recall.{action}"]
    assert (entry.user_id, entry.entity_id) == (recalls.user_id["regulator"], recall_id)
    assert not recalls.locked()


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_only_the_regulator_decides(recalls, action):
    recall_id = recalls.requested()
    calls = len(recalls.calls())
    assert code_of(recalls.decide(action, recall_id, who="maker")) == (403, "FORBIDDEN")
    # For another manufacturer the recall does not exist.
    assert code_of(recalls.decide(action, recall_id, who="other")) == (404, "NOT_FOUND")
    assert code_of(recalls.decide(action, str(uuid.uuid4()))) == (404, "NOT_FOUND")
    assert len(recalls.calls()) == calls and recalls.recall(recall_id).status == "OPEN"


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_a_refused_decision_changes_nothing(recalls, action):
    recall_id = recalls.requested()
    recalls.ledger.answer = refusal(409, "INVALID_STATE")
    assert code_of(recalls.decide(action, recall_id)) == (409, "INVALID_STATE")
    recall = recalls.recall(recall_id)
    assert (recall.status, recall.decision_reason, recall.decided_at) == ("OPEN", None, None)
    assert not recalls.locked()


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_an_unsettled_decision_keeps_the_recall_open(recalls, action):
    recall_id = recalls.requested()
    recalls.ledger.answer = LOST
    response = recalls.decide(action, recall_id)
    assert response.status_code == 202
    assert (response.json()["status"], response.json()["pending"]) == ("OPEN", True)
    assert recalls.locked()
    other = "reject" if action == "approve" else "approve"
    assert code_of(recalls.decide(other, recall_id)) == (409, "CHANGE_PENDING")
    # The request is on the ledger, the decision is not known to be.
    assert recalls.batch()["recallStatus"] == "REQUESTED"
    assert recalls.batch()["status"] == "COMMITTED"
    assert recalls.ids("distributor") == []


@pytest.mark.parametrize("first", ["approve", "reject"])
@pytest.mark.parametrize("second", ["approve", "reject"])
def test_a_decided_recall_is_refused_and_nothing_is_recorded(recalls, first, second):
    recall_id = recalls.requested()
    recalls.decide(first, recall_id, reason="first reason")
    calls, rows = len(recalls.calls()), len(recalls.stored(BlockchainTransaction))
    response = recalls.decide(second, recall_id, reason="second")
    assert code_of(response) == (409, "INVALID_STATE")
    assert len(recalls.calls()) == calls and len(recalls.stored(BlockchainTransaction)) == rows
    assert not recalls.locked()
    recall = recalls.recall(recall_id)
    assert recall.decision_reason == (None if first == "approve" else "first reason")


def test_a_repeated_key_of_a_decision_sends_nothing(recalls):
    recall_id = recalls.requested()
    headers = key()
    first = recalls.decide("reject", recall_id, headers=headers)
    calls = len(recalls.calls())
    again = recalls.decide("reject", recall_id, headers=headers)
    assert (again.status_code, again.json()) == (200, first.json())
    assert len(recalls.calls()) == calls


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_reconcile_applies_a_decision_the_ledger_holds(recalls, action):
    recall_id = recalls.requested()
    recalls.ledger.answer = LOST
    recalls.decide(action, recall_id)
    assert recalls.reconcile(held(recalls, action, recall_id)) == 0
    assert recalls.row(OPERATIONS[action]).status == "COMMITTED"
    recall = recalls.recall(recall_id)
    assert recall.status == DECIDED[action] and recall.decided_at is not None
    assert not recalls.locked()


@pytest.mark.parametrize(
    "action, on_peers",
    [
        ("approve", {"status": "OPEN", "rejectionReasonHash": ""}),
        ("approve", {"status": "REJECTED", "rejectionReasonHash": "0" * 64}),
        ("reject", {"status": "OPEN", "rejectionReasonHash": ""}),
        ("reject", {"status": "APPROVED", "rejectionReasonHash": ""}),
        ("reject", {"status": "REJECTED", "rejectionReasonHash": "0" * 64}),
    ],
)
def test_reconcile_drops_a_decision_the_ledger_does_not_hold(recalls, action, on_peers):
    recall_id = recalls.requested()
    recalls.ledger.answer = LOST
    recalls.decide(action, recall_id)
    assert recalls.reconcile(record(**on_peers)) == 0
    row = recalls.row(OPERATIONS[action])
    assert (row.status, row.error_code) == ("FAILED", "NOT_ON_LEDGER")
    recall = recalls.recall(recall_id)
    assert (recall.status, recall.decision_reason) == ("OPEN", None)
    assert not recalls.locked()


def test_a_decision_is_not_judged_from_a_missing_recall(recalls, capsys):
    """NOT_FOUND says nothing: the request is committed, so that peer is behind."""
    recall_id = recalls.requested()
    recalls.ledger.answer = LOST
    recalls.decide("approve", recall_id)
    assert recalls.reconcile(MISSING) == 1
    assert "still PENDING" in capsys.readouterr().out
    assert recalls.row("ApproveRecall").status == "PENDING" and recalls.locked()


def test_a_rejection_whose_reason_is_not_stored_is_left_unsettled(recalls, capsys):
    recall_id = recalls.requested()
    recalls.ledger.answer = LOST
    recalls.decide("reject", recall_id)
    recalls.session.rollback()
    recalls.session.execute(update(Recall).values(decision_reason=None))
    recalls.session.commit()
    assert recalls.reconcile(held(recalls, "reject", recall_id)) == 1
    assert "still PENDING" in capsys.readouterr().out
    assert recalls.row("RejectRecall").status == "PENDING"


def test_two_requests_at_the_same_moment_give_one_success(recalls, monkeypatch):
    start = len(recalls.calls())
    batch_id = recalls.batch_id()  # before the threads start: they share no session
    together(monkeypatch)
    who = ["maker", "regulator"]
    answers = one_loses(recalls, [partial(recalls.request, w, batch_id) for w in who])
    assert sorted(code_of(a) for a in answers) == [(201, None), (409, "CHANGE_PENDING")]
    assert len(recalls.stored(Recall)) == 1 and len(recalls.calls()) == start + 1


def test_approve_and_reject_at_the_same_moment_give_one_success(recalls, monkeypatch):
    recall_id = recalls.requested()
    start = len(recalls.calls())
    together(monkeypatch)
    answers = one_loses(recalls, [partial(recalls.decide, a, recall_id) for a in OPERATIONS])
    assert sorted(a.status_code for a in answers) == [200, 409]
    (refused,) = [a for a in answers if a.status_code == 409]
    assert refused.json()["code"] == "CHANGE_PENDING"
    assert len(recalls.calls()) == start + 1
    won = "APPROVED" if answers[0].status_code == 200 else "REJECTED"
    recall = recalls.recall(recall_id)
    assert recall.status == won
    assert recall.decision_reason == (None if won == "APPROVED" else "not a fault")


# --- Reading ---


def test_the_answer_of_a_read(recalls):
    recall_id = recalls.requested("regulator")
    recalls.decide("reject", recall_id)
    for who in ["maker", "regulator"]:
        shown = recalls.client[who].get(f"{RECALLS}/{recall_id}").json()
        assert shown == {
            "id": recall_id,
            "batchId": recalls.batch_id(),
            "medicineCode": "PCM-500",
            "brandName": "Calmol",
            "batchNo": "B-1",
            "requestedBy": "RegulatorMSP",
            "reason": REASON,
            "decisionReason": "not a fault",
            "status": "REJECTED",
            "pending": False,
            "requestedAt": shown["requestedAt"],
            "decidedAt": shown["decidedAt"],
        }
        assert shown["requestedAt"] and shown["decidedAt"]
        assert recalls.client[who].get(RECALLS).json() == [shown]


@pytest.mark.parametrize("who", ["distributor", "pharmacy"])
def test_distributors_and_pharmacies_see_only_approved_recalls(recalls, who):
    def seen(recall_id) -> tuple[list, tuple]:
        return recalls.ids(who), code_of(recalls.client[who].get(f"{RECALLS}/{recall_id}"))

    hidden = ([], (404, "NOT_FOUND"))
    first = recalls.requested()
    assert seen(first) == hidden
    recalls.decide("reject", first)
    assert seen(first) == hidden
    second = recalls.requested()
    recalls.ledger.answer = LOST
    recalls.decide("approve", second)
    assert seen(second) == hidden
    assert recalls.reconcile(held(recalls, "approve", second)) == 0
    assert seen(second) == ([second], (200, None))
    shown = recalls.client[who].get(f"{RECALLS}/{second}").json()
    assert (shown["reason"], shown["decisionReason"]) == (REASON, None)


def test_a_manufacturer_sees_the_recalls_of_its_own_batches(recalls):
    recall_id = recalls.requested("regulator")
    assert recalls.ids("maker") == recalls.ids("regulator") == [recall_id]
    assert recalls.ids("other") == []
    assert code_of(recalls.client["other"].get(f"{RECALLS}/{recall_id}")) == (404, "NOT_FOUND")
    assert code_of(recalls.client["maker"].get(f"{RECALLS}/{uuid.uuid4()}")) == (404, "NOT_FOUND")


def test_the_list_is_newest_first_paged_and_total(recalls):
    made = []
    for _ in range(3):
        made.append(recalls.requested())
        recalls.decide("reject", made[-1])
    assert recalls.ids("maker") == made[::-1]
    assert recalls.ids("maker", "?limit=1&offset=1") == [made[1]]
    assert code_of(recalls.client["maker"].get(f"{RECALLS}?limit=101")) == (400, "INVALID_INPUT")
    recalls.session.rollback()
    recalls.session.execute(update(Recall).values(requested_at=func.now()))
    recalls.session.commit()
    pages = [recalls.ids("maker", f"?limit=1&offset={n}")[0] for n in range(3)]
    assert pages == sorted(made, key=uuid.UUID, reverse=True)


def test_a_list_asks_the_database_no_more_for_more_recalls(recalls):
    def read():
        assert recalls.client["maker"].get(RECALLS).status_code == 200

    recalls.decide("reject", recalls.requested())
    one = statements_run(recalls.session, read)
    recalls.decide("reject", recalls.requested())
    recalls.decide("reject", recalls.requested())
    assert statements_run(recalls.session, read) == one


# --- The batch, and the packs ---


def test_a_batch_says_what_its_recalls_say(recalls):
    def says() -> str:
        (listed,) = recalls.client["maker"].get(BATCHES).json()
        assert listed == recalls.batch() and listed["status"] == "COMMITTED"
        return listed["recallStatus"]

    assert says() == "NONE"
    recall_id = recalls.requested()
    assert says() == "REQUESTED"
    recalls.decide("reject", recall_id)
    assert says() == "NONE"
    recalls.decide("approve", recalls.requested())
    assert says() == "RECALLED"


def test_a_batch_of_another_medicine_is_not_marked(recalls):
    medicine = make_medicine(recalls.session, recalls.org["maker"], "IBU")
    medicine_id = str(medicine.id)
    recalls.session.rollback()
    new = recalls.client["maker"].post(BATCHES, json=body(medicine_id, "B-9"), headers=key()).json()
    assert new["recallStatus"] == "NONE"
    assert recalls.request(batch_id=new["id"]).status_code == 201
    listed = recalls.client["maker"].get(BATCHES).json()
    assert {each["batchNo"]: each["recallStatus"] for each in listed} == {
        "B-1": "NONE",
        "B-9": "REQUESTED",
    }


def test_after_approval_the_refusal_of_the_contract_reaches_the_caller(recalls):
    """The contract enforces a recall. Here: its answer passes through, and packs that are on
    their way can still be sent back."""
    first = recalls.shipped()
    second = recalls.shipped(codes=recalls.codes[2:4])
    sellable = recalls.codes[4]
    recalls.act("accept", recalls.shipped(codes=[sellable]))
    onward = recalls.shipped("distributor", "pharmacy", codes=[sellable])
    recalls.act("accept", onward, who="pharmacy")
    recalls.decide("approve", recalls.requested())
    recalls.ledger.answer = refusal(409, "RECALLED")
    assert code_of(recalls.act("accept", first)) == (409, "RECALLED")
    assert code_of(recalls.ship(codes=recalls.codes[5:6])) == (409, "RECALLED")
    sale = recalls.client["pharmacy"].post(
        "/api/v1/sales", json={"unitCode": sellable}, headers=key()
    )
    assert code_of(sale) == (409, "RECALLED")
    recalls.ledger.answer = recalls.ledger.succeed
    assert recalls.act("reject", first).status_code == 200
    assert recalls.act("cancel", second).status_code == 200


# --- Packs in stock ---


def stock(recalls, who) -> list:
    response = recalls.client[who].get("/api/v1/units")
    assert response.status_code == 200, response.json()
    return response.json()


def test_the_regulator_finds_the_batch_to_recall_in_stock(recalls):
    """No other route shows the regulator the ID of a batch."""
    batch_id = stock(recalls, "regulator")[0]["batchId"]
    assert recalls.request("regulator", batch_id=batch_id).status_code == 201


def test_stock_says_recalled_only_once_an_approval_is_settled(recalls):
    pack = recalls.codes[0]
    recalls.act("accept", recalls.shipped(codes=[pack]))

    def says() -> set:
        seen = stock(recalls, "distributor") + stock(recalls, "regulator")
        return {each["recalled"] for each in seen}

    assert says() == {False}
    recalls.ledger.answer = LOST
    recall_id = recalls.request().json()["id"]
    assert says() == {False}  # an unsettled request
    assert recalls.reconcile(requested_on_ledger(recalls, recall_id)) == 0
    assert says() == {False}  # an open one
    recalls.ledger.answer = LOST
    recalls.decide("approve", recall_id)
    assert says() == {False}  # an unsettled approval
    assert recalls.reconcile(held(recalls, "approve", recall_id)) == 0
    assert says() == {True}


def test_only_the_packs_of_the_recalled_batch_are_marked(recalls):
    maker = recalls.client["maker"]
    medicine_id = str(recalls.stored(MedicineBatch)[0].medicine_id)
    recalls.session.rollback()
    recalls.ledger.answer = recalls.ledger.succeed
    other = maker.post(BATCHES, json=body(medicine_id, "B-2"), headers=key()).json()["id"]
    assert (
        maker.post(f"{BATCHES}/{other}/units", json={"count": 1}, headers=key()).status_code == 201
    )
    recall_id = recalls.request(batch_id=other).json()["id"]
    assert recalls.decide("approve", recall_id).status_code == 200
    marked = {(each["batchNo"], each["recalled"]) for each in stock(recalls, "maker")}
    assert marked == {("B-1", False), ("B-2", True)}
