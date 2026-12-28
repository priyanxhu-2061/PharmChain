"""What a buyer's phone keeps for a check without a connection:
GET /api/v1/verify/offline-bundle. Nobody is signed in."""

import uuid
from datetime import UTC, date, datetime

import pytest
from conftest import log_in, make_user
from sqlalchemy import select
from test_batches import MAKER, make_medicine, stopped
from test_verify import (  # noqa: F401 (the fixture)
    KEY_READ,
    MAKER_KEY,
    NO_RESULT,
    OTHER_KEY,
    answering,
    code_of,
    pack,
    public_pem,
)

from app.models import (
    BlockchainTransaction,
    Medicine,
    MedicineBatch,
    Organisation,
    Recall,
    User,
)
from app.services.effects import APPROVE_RECALL

BUNDLE = "/api/v1/verify/offline-bundle"
OTHER_MAKER = "clerk@other.medishield.example"


def bundle(pack) -> dict:  # noqa: F811
    response = pack.client.get(BUNDLE)
    assert response.status_code == 200, response.json()
    return response.json()


def add_batch(db, medicine, batch_no) -> MedicineBatch:
    batch = MedicineBatch(
        id=uuid.uuid4(), medicine_id=medicine.id, batch_no=batch_no, data_hash="0" * 64,
        manufacture_date=date(2024, 1, 31), expiry_date=date(2028, 1, 31),
    )  # fmt: skip
    db.add(batch)
    db.flush()
    return batch


def add_recall(db, batch_id, status="APPROVED") -> Recall:
    maker = db.scalars(select(User).where(User.email == MAKER)).one()
    recall = Recall(
        id=uuid.uuid4(), batch_id=batch_id, requested_by_org=maker.organisation_id,
        requested_by=maker.id, reason="glass", status=status,
    )  # fmt: skip
    db.add(recall)
    db.flush()
    return recall


def test_it_holds_the_makers_with_their_keys_and_the_time(pack):  # noqa: F811
    pack.change(Organisation, name="Himal Medicines")
    before = datetime.now(UTC)
    answer = bundle(pack)
    assert answer.pop("generatedAt").endswith("Z")
    assert answer == {
        "manufacturers": [
            {
                "mspId": "ManufacturerMSP",
                "name": "Himal Medicines",
                "labelPublicKey": public_pem(MAKER_KEY),
            }
        ],
        "recalledBatches": [],
    }
    assert before <= datetime.fromisoformat(bundle(pack)["generatedAt"]) <= datetime.now(UTC)


def test_the_keys_are_those_of_the_ledger_read_as_the_service(pack):  # noqa: F811
    bundle(pack)
    (call,) = pack.ledger.calls
    assert (call.operation, call.args) == (KEY_READ, {"mspId": "ManufacturerMSP"})
    # Remembered, like the key of any label.
    bundle(pack)
    assert len(pack.ledger.calls) == 1


def by_maker(answers):
    """The ledger's answer about each manufacturer."""
    return lambda call: answering(answers[call.args["mspId"]])(call)


def test_a_maker_without_a_key_is_left_out_and_the_others_are_sorted(pack):  # noqa: F811
    make_user(pack.db, "a@a.example", "ZuluMSP", "MANUFACTURER")
    make_user(pack.db, "b@b.example", "AlphaMSP", "MANUFACTURER")
    pack.db.commit()
    pack.instead[KEY_READ] = by_maker({
        "ManufacturerMSP": pack.organisation,
        "ZuluMSP": pack.organisation | {"mspId": "ZuluMSP", "labelPublicKey": ""},
        "AlphaMSP": pack.organisation | {"labelPublicKey": public_pem(OTHER_KEY)},
    })  # fmt: skip
    found = [(each["mspId"], each["labelPublicKey"]) for each in bundle(pack)["manufacturers"]]
    assert found == [
        ("AlphaMSP", public_pem(OTHER_KEY)),
        ("ManufacturerMSP", public_pem(MAKER_KEY)),
    ]


@pytest.mark.parametrize("answer", [stopped, answering(None), answering({"labelPublicKey": "x"})])
def test_a_ledger_that_cannot_be_read_gives_no_shorter_list(pack, answer):  # noqa: F811
    make_user(pack.db, "b@b.example", "AlphaMSP", "MANUFACTURER")
    pack.db.commit()
    known = answering(pack.organisation)
    answers = {"AlphaMSP": known, "ManufacturerMSP": answer}
    pack.instead[KEY_READ] = lambda call: answers[call.args["mspId"]](call)
    assert code_of(pack.client.get(BUNDLE)) == NO_RESULT


def test_it_lists_batches_with_an_approved_and_settled_recall_only(pack):  # noqa: F811
    db = pack.db
    medicine = db.scalars(select(Medicine)).one()
    add_recall(db, pack.batch_id)
    add_recall(db, add_batch(db, medicine, "OPEN-1").id, "OPEN")
    add_recall(db, add_batch(db, medicine, "REJECTED-1").id, "REJECTED")
    # Its approval was sent, and nobody knows yet whether the ledger took it.
    waiting = add_recall(db, add_batch(db, medicine, "WAITING-1").id, "OPEN")
    sent = BlockchainTransaction(
        idempotency_key=uuid.uuid4(), function_name=APPROVE_RECALL, entity_type="recall",
        entity_id=str(waiting.id), request_hash="0" * 64, status="PENDING",
    )  # fmt: skip
    db.add(sent)
    db.commit()
    assert bundle(pack)["recalledBatches"] == [
        {"mspId": "ManufacturerMSP", "medicineCode": "PCM-500", "batchNo": "B-1"}
    ]


def test_recalled_batches_are_sorted_and_each_is_there_once(pack):  # noqa: F811
    db = pack.db
    other = make_user(db, OTHER_MAKER, "AlphaMSP", "MANUFACTURER")
    first = db.scalars(select(Medicine)).one()
    second = make_medicine(db, first.manufacturer_id, "AMX-250")
    theirs = make_medicine(db, other.organisation_id, "ZZZ-1")
    for medicine, batch_no in ((first, "b-3"), (first, "B-2"), (second, "Z-9"), (theirs, "Z-1")):
        add_recall(db, add_batch(db, medicine, batch_no).id)
    # The contract allows one recall of a batch. A second row must still not show it twice.
    add_recall(db, pack.batch_id)
    add_recall(db, pack.batch_id)
    db.commit()
    pack.instead[KEY_READ] = answering(pack.organisation)
    assert [tuple(each.values()) for each in bundle(pack)["recalledBatches"]] == [
        ("AlphaMSP", "ZZZ-1", "Z-1"),
        ("ManufacturerMSP", "AMX-250", "Z-9"),
        ("ManufacturerMSP", "PCM-500", "B-1"),
        ("ManufacturerMSP", "PCM-500", "B-2"),
        ("ManufacturerMSP", "PCM-500", "b-3"),
    ]


def test_it_is_public_and_the_same_with_a_session_and_sets_no_cookie(pack):  # noqa: F811
    without = pack.client.get(BUNDLE)
    assert without.status_code == 200
    assert "set-cookie" not in without.headers
    log_in(pack.client, MAKER)
    with_one = pack.client.get(BUNDLE)
    assert "set-cookie" not in with_one.headers
    assert with_one.json() | {"generatedAt": ""} == without.json() | {"generatedAt": ""}
