"""Stock, and the ledger's history of a pack with the check of our record against it."""

import base64
import uuid
from datetime import date

import httpx
import pytest
import test_sales
from conftest import refusal, statements_run
from sqlalchemy import select, update
from test_batches import BATCHES, body, key, stopped
from test_sales import sell, unit
from test_shipments import MSP, code_of
from test_units import LOST

from app.core.db import get_engine
from app.core.hashing import batch_hash
from app.models import Medicine, MedicineBatch, MedicineUnit, ScratchVerifier

UNITS = "/api/v1/units"
system, shop = test_sales.system, test_sales.shop


def stock(shop, who, **params) -> list:
    response = shop.client[who].get(UNITS, params=params)
    assert response.status_code == 200, response.json()
    return response.json()


def codes_of(rows) -> list:
    return [row["unitCode"] for row in rows]


# --- Stock ---


@pytest.mark.parametrize(
    "who, held",
    [("maker", slice(2, 6)), ("distributor", slice(0)), ("pharmacy", slice(0, 2)),
     ("regulator", slice(0, 6)), ("rival", slice(0))],
)  # fmt: skip
def test_each_organisation_sees_its_own_stock_and_the_regulator_all(shop, who, held):
    assert codes_of(stock(shop, who)) == sorted(shop.codes[held])


def test_the_regulator_sees_who_owns_each_pack(shop):
    owners = {row["unitCode"]: row["ownerMsp"] for row in stock(shop, "regulator")}
    assert owners == {code: "PharmacyMSP" for code in shop.codes[:2]} | {
        code: "ManufacturerMSP" for code in shop.codes[2:]
    }


def test_a_stock_row_holds_what_a_table_needs(shop):
    row = stock(shop, "pharmacy")[0]
    assert row.pop("syncedAt") is not None
    assert row == {
        "batchId": str(shop.stored(MedicineBatch)[0].id),
        "recalled": False,
        "unitCode": min(shop.codes[:2]),
        "ownerMsp": "PharmacyMSP",
        "medicineCode": "PCM-500",
        "brandName": "Calmol",
        "batchNo": "B-1",
        "expiryDate": "2028-01-31",
        "status": "AT_PHARMACY",
        "pending": False,
    }


def test_packs_on_their_way_are_still_the_senders(shop):
    shop.shipped(codes=shop.codes[2:3])
    assert shop.codes[2] in codes_of(stock(shop, "maker", status="IN_TRANSIT"))
    assert stock(shop, "distributor") == []


def test_units_whose_registration_is_unsettled_are_pending(shop):
    maker = shop.client["maker"]
    medicine_id = shop.stored(Medicine)[0].id
    batch = maker.post(BATCHES, json=body(medicine_id, "B-2"), headers=key()).json()["id"]
    shop.ledger.answer = lambda call: (
        LOST if call.operation == "RegisterMedicineUnits" else shop.ledger.succeed
    )(call)
    made = maker.post(f"{BATCHES}/{batch}/units", json={"count": 1}, headers=key()).json()
    (row,) = stock(shop, "maker", batch_id=batch)
    assert (row["unitCode"], row["status"], row["pending"], row["syncedAt"]) == (
        made["unitCodes"][0], "REGISTERED", True, None,
    )  # fmt: skip


def test_stock_is_filtered_and_paged(shop):
    sell(shop)
    assert codes_of(stock(shop, "pharmacy", status="SOLD")) == [shop.codes[0]]
    assert codes_of(stock(shop, "pharmacy", status="AT_PHARMACY")) == [shop.codes[1]]
    assert stock(shop, "pharmacy", batch_id=str(uuid.uuid4())) == []
    batch = str(shop.stored(MedicineBatch)[0].id)
    assert len(stock(shop, "regulator", batch_id=batch)) == 6
    pages = [stock(shop, "regulator", limit=4, offset=n) for n in (0, 4)]
    assert codes_of(pages[0] + pages[1]) == sorted(shop.codes)


def test_one_pack_is_found_by_its_code(shop):
    mine, makers = shop.codes[0], shop.codes[2]
    assert codes_of(stock(shop, "pharmacy", unit_code=mine)) == [mine]
    assert codes_of(stock(shop, "regulator", unit_code=makers)) == [makers]
    # Exactly this code, not a part of one.
    assert stock(shop, "pharmacy", unit_code=mine[:-1]) == []


@pytest.mark.parametrize("who", ["pharmacy", "distributor", "rival"])
def test_another_organisations_code_looks_like_an_unknown_one(shop, who):
    assert stock(shop, who, unit_code=shop.codes[2]) == []
    assert stock(shop, who, unit_code="NOSUCHUNIT") == []


def test_the_code_filter_works_with_the_others(shop):
    code = shop.codes[0]
    batch = str(shop.stored(MedicineBatch)[0].id)
    found = stock(shop, "pharmacy", unit_code=code, status="AT_PHARMACY", batch_id=batch)
    assert codes_of(found) == [code]
    assert stock(shop, "pharmacy", unit_code=code, status="SOLD") == []
    assert stock(shop, "pharmacy", unit_code=code, batch_id=str(uuid.uuid4())) == []


@pytest.mark.parametrize(
    "params",
    [
        {"status": "LOST"},
        {"batch_id": "B-1"},
        {"limit": 101},
        {"offset": -1},
        {"unit_code": ""},
        {"unit_code": "A" * 65},
        {"unit_code": "A\u200bB"},
    ],
)
def test_a_wrong_stock_filter_is_refused(shop, params):
    response = shop.client["regulator"].get(UNITS, params=params)
    assert code_of(response) == (400, "INVALID_INPUT")


def test_stock_asks_the_database_no_more_for_more_units(shop):
    def asked(limit) -> int:
        def read():
            assert len(stock(shop, "regulator", limit=limit)) == limit

        return statements_run(shop.session, read)

    assert asked(1) == asked(6)


def test_stock_needs_no_ledger(shop):
    shop.ledger.answer = stopped
    before = len(shop.ledger.calls)
    assert len(stock(shop, "pharmacy")) == 2
    assert len(shop.ledger.calls) == before


# --- History ---


class Peer:
    """What the ledger holds of the first pack: as it was registered, then sold."""

    def __init__(self, shop) -> None:
        held = unit(shop)
        (batch,) = shop.stored(MedicineBatch)
        self.batch_hash = batch.data_hash
        current = {
            "unitId": held.unit_code,
            "batchId": str(batch.id),
            "ownerMsp": "PharmacyMSP",
            "status": "AT_PHARMACY",
            "dataHash": held.data_hash,
            "currentShipmentId": "",
        }
        first = current | {"ownerMsp": "ManufacturerMSP", "status": "REGISTERED"}
        sent = first | {"status": "IN_TRANSIT", "currentShipmentId": "shipment-1"}
        self.entries = [
            {"txId": f"tx-{n}", "timestamp": f"2026-12-0{n}T10:00:00.000Z", "unit": each}
            for n, each in enumerate((first, sent, current), start=1)
        ]
        # What a request for the batch gets.
        self.batch = lambda call: httpx.Response(
            200, json={"result": {"dataHash": self.batch_hash}, "txId": None}
        )

    def __call__(self, call):
        if call.operation == "GetBatch":
            return self.batch(call)
        assert call.operation == "GetMedicineHistory"
        return httpx.Response(200, json={"result": self.entries, "txId": None})


@pytest.fixture
def peer(shop):
    peer = Peer(shop)
    shop.ledger.answer = peer
    before = len(shop.ledger.calls)
    shop.calls = lambda: shop.ledger.calls[before:]
    return peer


def history(shop, who="pharmacy", code=None):
    return shop.client[who].get(f"{UNITS}/{code or shop.codes[0]}/history")


def test_the_history_is_the_ledgers_oldest_first(shop, peer):
    response = history(shop)
    assert response.status_code == 200
    answer = response.json()
    assert (answer["unitCode"], answer["recordMatches"]) == (shop.codes[0], True)
    assert answer["entries"][:2] == [
        {
            "txId": "tx-1",
            "timestamp": "2026-12-01T10:00:00Z",
            "ownerMsp": "ManufacturerMSP",
            "status": "REGISTERED",
            "shipmentId": None,
        },
        {
            "txId": "tx-2",
            "timestamp": "2026-12-02T10:00:00Z",
            "ownerMsp": "ManufacturerMSP",
            "status": "IN_TRANSIT",
            "shipmentId": "shipment-1",
        },
    ]
    assert [entry["txId"] for entry in answer["entries"]] == ["tx-1", "tx-2", "tx-3"]


@pytest.mark.parametrize("who", ["pharmacy", "regulator"])
def test_the_ledger_is_asked_as_the_callers_organisation(shop, peer, who):
    assert history(shop, who).json()["recordMatches"] is True
    assert [(c.msp_id, c.operation) for c in shop.calls()] == [
        (MSP[who], "GetMedicineHistory"), (MSP[who], "GetBatch"),
    ]  # fmt: skip
    history_call, batch_call = shop.calls()
    assert history_call.args == {"unitId": shop.codes[0]}
    assert batch_call.args == {"batchId": str(shop.stored(MedicineBatch)[0].id)}


@pytest.mark.parametrize("who", ["maker", "distributor", "rival"])
def test_who_does_not_hold_the_pack_learns_nothing(shop, peer, who):
    unknown = history(shop, who, "NOSUCHUNIT")
    response = history(shop, who)
    assert code_of(response) == (404, "NOT_FOUND")
    assert response.json() == unknown.json()
    assert shop.calls() == []


def change(shop, table, **values) -> None:
    """A direct edit in PostgreSQL."""
    shop.session.rollback()
    shop.session.execute(update(table).values(**values))
    shop.session.commit()


@pytest.mark.parametrize(
    "table, values",
    [
        (Medicine, {"brand_name": "Calmol Extra"}),
        (Medicine, {"generic_name": "Ibuprofen"}),
        (Medicine, {"strength": "650 mg"}),
        (Medicine, {"dosage_form": "syrup"}),
        (Medicine, {"code": "PCM-650"}),
        (MedicineBatch, {"batch_no": "B-9"}),
        (MedicineBatch, {"manufacture_date": date(2026, 2, 1)}),
        (MedicineBatch, {"expiry_date": date(2029, 1, 31)}),
        (ScratchVerifier, {"verifier": bytes(32)}),
    ],
)
def test_an_edit_in_postgresql_is_noticed(shop, peer, table, values):
    change(shop, table, **values)
    response = history(shop)
    assert response.status_code == 200
    assert response.json()["recordMatches"] is False


def test_another_manufacturer_of_the_medicine_is_noticed(shop, peer):
    change(shop, Medicine, manufacturer_id=shop.org["rival"])
    assert history(shop).json()["recordMatches"] is False


def test_a_pack_moved_to_another_batch_is_noticed(shop, peer):
    """The other batch is on the ledger too, with the same number and dates, so neither the
    pack's hash nor the batch's differs."""
    medicine = shop.stored(Medicine)[0]
    other = Medicine(
        manufacturer_id=shop.org["rival"],
        code=medicine.code,
        brand_name=medicine.brand_name,
        generic_name=medicine.generic_name,
        strength=medicine.strength,
        dosage_form=medicine.dosage_form,
    )
    shop.session.add(other)
    shop.session.flush()
    (batch,) = shop.session.scalars(select(MedicineBatch)).all()
    copy = MedicineBatch(
        medicine_id=other.id,
        batch_no=batch.batch_no,
        manufacture_date=batch.manufacture_date,
        expiry_date=batch.expiry_date,
        data_hash=batch.data_hash,
    )
    shop.session.add(copy)
    shop.session.flush()
    peer.batch_hash = batch_hash(copy, other, MSP["rival"])
    shop.session.commit()
    change(shop, MedicineUnit, batch_id=copy.id)
    assert history(shop).json()["recordMatches"] is False


def test_a_missing_verifier_is_noticed(shop, peer):
    shop.session.rollback()
    shop.session.execute(ScratchVerifier.__table__.delete())
    shop.session.commit()
    assert history(shop).json()["recordMatches"] is False


def test_another_batch_hash_on_the_ledger_is_noticed(shop, peer):
    peer.batch_hash = "0" * 64
    assert history(shop).json()["recordMatches"] is False


@pytest.mark.parametrize("answer", [stopped, refusal(404, "NOT_FOUND")])
def test_without_the_batch_the_comparison_is_unknown(shop, peer, answer):
    peer.batch = answer
    response = history(shop)
    assert response.status_code == 200
    assert response.json()["recordMatches"] is None
    assert len(response.json()["entries"]) == 3


def test_a_difference_in_the_pack_needs_no_batch(shop, peer):
    change(shop, ScratchVerifier, verifier=bytes(32))
    peer.batch = stopped
    assert history(shop).json()["recordMatches"] is False


@pytest.mark.parametrize(
    "answer, status, code",
    [
        (stopped, 503, "LEDGER_UNAVAILABLE"),
        (refusal(503, "LEDGER_UNAVAILABLE"), 503, "LEDGER_UNAVAILABLE"),
        (refusal(403, "ORG_NOT_APPROVED"), 403, "ORG_NOT_APPROVED"),
        (refusal(404, "NOT_FOUND"), 404, "NOT_FOUND"),
    ],
)
def test_without_a_history_there_is_an_error_and_stock_still_works(shop, answer, status, code):
    shop.ledger.answer = answer
    assert code_of(history(shop)) == (status, code)
    assert len(stock(shop, "pharmacy")) == 2


def answering(result):
    return lambda call: httpx.Response(200, json={"result": result, "txId": None})


def spoiled(entries: list, part: str | None, field: str) -> list:
    """The history with one field of its last entry gone."""
    last = dict(entries[-1])
    if part:
        last[part] = {name: value for name, value in last[part].items() if name != field}
    else:
        del last[field]
    return [*entries[:-1], last]


@pytest.mark.parametrize("result", [None, [], {}, "history", [None], [{"unit": None}]])
def test_an_unusable_history_is_no_history(shop, result):
    shop.ledger.answer = answering(result)
    assert code_of(history(shop)) == (503, "LEDGER_UNAVAILABLE")


@pytest.mark.parametrize(
    "part, field",
    [(None, "txId"), (None, "timestamp"), (None, "unit"), ("unit", "ownerMsp"),
     ("unit", "status"), ("unit", "currentShipmentId"), ("unit", "dataHash"),
     ("unit", "batchId")],
)  # fmt: skip
def test_a_history_with_a_missing_field_is_no_history(shop, peer, part, field):
    peer.entries = spoiled(peer.entries, part, field)
    assert code_of(history(shop)) == (503, "LEDGER_UNAVAILABLE")


@pytest.mark.parametrize("result", [None, [], "batch", {}, {"dataHash": None}])
def test_with_an_unusable_batch_the_comparison_is_unknown(shop, peer, result):
    peer.batch = answering(result)
    response = history(shop)
    assert response.status_code == 200
    assert response.json()["recordMatches"] is None


def with_data_hash(entries: list, value: object) -> list:
    last = entries[-1]
    return [*entries[:-1], last | {"unit": last["unit"] | {"dataHash": value}}]


@pytest.mark.parametrize("value", [None, 1, ["0" * 64], {}])
def test_a_history_whose_hash_is_not_text_is_no_history(shop, peer, value):
    peer.entries = with_data_hash(peer.entries, value)
    assert code_of(history(shop)) == (503, "LEDGER_UNAVAILABLE")


def test_without_our_own_hash_a_missing_one_on_the_ledger_does_not_match(shop, peer):
    """Without its verifier the pack's hash cannot be calculated: nothing equals nothing."""
    shop.session.rollback()
    shop.session.execute(ScratchVerifier.__table__.delete())
    shop.session.commit()
    peer.entries = with_data_hash(peer.entries, None)
    assert code_of(history(shop)) == (503, "LEDGER_UNAVAILABLE")


def test_no_connection_is_held_while_the_ledger_is_read(shop, peer):
    held = []
    shop.session.rollback()

    def look(call):
        held.append(get_engine().pool.checkedout())
        return peer(call)

    shop.ledger.answer = look
    assert history(shop).json()["recordMatches"] is True
    assert held == [0, 0]


def test_no_answer_holds_a_verifier(shop, peer):
    verifiers = [row.verifier for row in shop.stored(ScratchVerifier)]
    answers = history(shop).text + history(shop, "regulator").text
    shop.ledger.answer = shop.ledger.succeed
    answers += sell(shop).text + shop.client["pharmacy"].get("/api/v1/sales").text
    answers += shop.client["regulator"].get(UNITS).text
    for verifier in verifiers:
        for written in (verifier.hex(), base64.b64encode(verifier).decode()[:20]):
            assert written not in answers
    assert "verifier" not in answers.lower()
