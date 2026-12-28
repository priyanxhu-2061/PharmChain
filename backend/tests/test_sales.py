"""Recording the sale of a pack."""

from functools import partial

import httpx
import pytest
import test_shipments
from conftest import browser, log_in, make_user, refusal, statements_run
from test_batches import key, stopped
from test_shipments import MISSING, code_of, one_loses, together
from test_units import LOST

from app.models import AuditLog, BlockchainTransaction, MedicineUnit, Sale

SALES = "/api/v1/sales"
# Five signed-in organisations and six committed units of the manufacturer.
system = test_shipments.system


def stock_pharmacy(system) -> None:
    """Moves the first two units to the pharmacy."""
    codes = system.codes[:2]
    first = system.shipped(codes=codes)
    assert system.act("accept", first).status_code == 200
    second = system.shipped("distributor", "pharmacy", codes)
    assert system.act("accept", second, who="pharmacy").status_code == 200


@pytest.fixture
def shop(system):
    """The pharmacy holds the first two units. calls() starts after that."""
    stock_pharmacy(system)
    before = len(system.ledger.calls)
    system.calls = lambda: system.ledger.calls[before:]
    return system


def sell(shop, code=None, who="pharmacy", headers=None):
    body = {"unitCode": code or shop.codes[0]}
    return shop.client[who].post(SALES, json=body, headers=headers or key())


def listed(shop) -> list:
    response = shop.client["pharmacy"].get(SALES)
    assert response.status_code == 200
    return response.json()


def unit(shop, code=None) -> MedicineUnit:
    code = code or shop.codes[0]
    (found,) = [u for u in shop.stored(MedicineUnit) if u.unit_code == code]
    return found


def state(shop) -> tuple[str, bool]:
    return unit(shop).status_cache, unit(shop).pending_tx_id is not None


def sale_rows(shop) -> list:
    return [(s.id, s.unit_id, s.sold_at) for s in shop.stored(Sale)]


def transactions(shop) -> list:
    rows = [r for r in shop.stored(BlockchainTransaction) if r.function_name == "RecordSale"]
    return sorted(rows, key=lambda r: r.created_at)


def on_ledger(status: str):
    """An "answer" for FakeLedger: the unit as a peer holds it."""
    return lambda call: httpx.Response(200, json={"result": {"status": status}, "txId": None})


def test_a_committed_sale_marks_the_pack_sold(shop):
    before = unit(shop).synced_at
    response = sell(shop)
    assert response.status_code == 201
    (row,) = transactions(shop)
    assert response.json() == {"unitCode": shop.codes[0], "pending": False, "txId": row.tx_id}
    assert (row.status, row.entity_type, row.entity_id) == (
        "COMMITTED", "medicine_unit", shop.codes[0],
    )  # fmt: skip
    assert state(shop) == ("SOLD", False)
    assert unit(shop).synced_at > before
    (sale,) = shop.stored(Sale)
    assert (sale.unit_id, sale.pharmacy_id, sale.sold_by) == (
        unit(shop).id, shop.org["pharmacy"], shop.user_id["pharmacy"],
    )  # fmt: skip
    assert sale.sold_at is not None
    (call,) = shop.calls()
    assert (call.msp_id, call.operation, call.args) == (
        "PharmacyMSP", "RecordSale", {"unitId": shop.codes[0]},
    )  # fmt: skip
    (entry,) = [e for e in shop.stored(AuditLog) if e.action == "sale.record"]
    assert (entry.entity_type, entry.entity_id) == ("medicine_unit", shop.codes[0])


def test_a_pharmacy_lists_its_sales(shop):
    sell(shop)
    sell(shop, shop.codes[1])
    newest, oldest = listed(shop)
    assert (newest["unitCode"], oldest["unitCode"]) == (shop.codes[1], shop.codes[0])
    assert set(oldest) == {
        "unitCode", "medicineCode", "brandName", "batchNo", "soldAt", "pending",
    }  # fmt: skip
    assert (oldest["medicineCode"], oldest["brandName"], oldest["batchNo"], oldest["pending"]) == (
        "PCM-500", "Calmol", "B-1", False,
    )  # fmt: skip
    pages = [shop.client["pharmacy"].get(SALES, params={"limit": 1, "offset": n}) for n in (0, 1)]
    assert [page.json() for page in pages] == [[newest], [oldest]]


def test_another_pharmacy_sees_none_of_them(shop):
    sell(shop)
    make_user(shop.session, "other@x.example", "OtherMSP", "PHARMACY")
    other = browser(shop.api)
    log_in(other, "other@x.example")
    assert other.get(SALES).json() == []


def test_the_list_asks_the_database_no_more_for_more_sales(shop):
    sell(shop)
    one = statements_run(shop.session, partial(listed, shop))
    sell(shop, shop.codes[1])
    assert statements_run(shop.session, partial(listed, shop)) == one


@pytest.mark.parametrize("who", ["maker", "distributor", "regulator"])
def test_only_a_pharmacy_sells_and_lists_sales(shop, who):
    assert code_of(sell(shop, who=who)) == (403, "FORBIDDEN")
    assert code_of(shop.client[who].get(SALES)) == (403, "FORBIDDEN")
    assert shop.calls() == [] and shop.stored(Sale) == []


@pytest.mark.parametrize(
    "body",
    [{}, {"unitCode": ""}, {"unitCode": "a\u0000b"}, {"unitCode": "x" * 65},
     {"unitCode": "x", "customer": "someone"}],
)  # fmt: skip
def test_a_wrong_sale_request_is_refused(shop, body):
    response = shop.client["pharmacy"].post(SALES, json=body, headers=key())
    assert code_of(response) == (400, "INVALID_INPUT")


def test_a_pack_that_is_not_the_pharmacys_is_answered_like_an_unknown_one(shop):
    headers = key()
    unknown = sell(shop, "NOSUCHUNIT", headers=headers)
    others = sell(shop, shop.codes[2], headers=headers)  # the manufacturer's
    assert code_of(unknown) == (404, "NOT_FOUND")
    assert others.json() == unknown.json()
    assert shop.calls() == [] and shop.stored(Sale) == [] and transactions(shop) == []
    assert unit(shop, shop.codes[2]).pending_tx_id is None
    assert sell(shop, headers=headers).status_code == 201  # the key stayed free


def test_a_pack_whose_acceptance_is_unsettled_is_pending(system):
    codes = system.codes[:1]
    first = system.shipped(codes=codes)
    system.act("accept", first)
    second = system.shipped("distributor", "pharmacy", codes)
    system.ledger.answer = LOST
    system.act("accept", second, who="pharmacy")
    assert code_of(sell(system)) == (409, "CHANGE_PENDING")
    assert system.stored(Sale) == []


@pytest.mark.parametrize(
    "status, code",
    [(403, "NOT_OWNER"), (409, "EXPIRED"), (409, "RECALLED"), (409, "INVALID_STATE"),
     (409, "ALREADY_SOLD")],
)  # fmt: skip
def test_a_refused_sale_leaves_no_sale(shop, status, code):
    shop.ledger.answer = refusal(status, code)
    headers = key()
    assert code_of(sell(shop, headers=headers)) == (status, code)
    assert shop.stored(Sale) == []
    assert state(shop) == ("AT_PHARMACY", False)
    (row,) = transactions(shop)
    assert (row.status, row.error_code) == ("FAILED", code)
    assert code_of(sell(shop, headers=headers)) == (status, code) and len(shop.calls()) == 1


def test_a_stopped_ledger_leaves_no_sale(shop):
    shop.ledger.answer = stopped
    assert code_of(sell(shop)) == (503, "LEDGER_UNAVAILABLE")
    assert shop.stored(Sale) == [] and state(shop) == ("AT_PHARMACY", False)


def test_an_unsettled_sale_is_pending_and_holds_the_pack(shop):
    shop.ledger.answer = LOST
    headers = key()
    response = sell(shop, headers=headers)
    assert response.status_code == 202
    assert response.json() == {"unitCode": shop.codes[0], "pending": True, "txId": "tx-lost"}
    assert state(shop) == ("AT_PHARMACY", True)
    assert [sale["pending"] for sale in listed(shop)] == [True]
    again = sell(shop, headers=headers)
    assert (again.status_code, again.json()) == (202, response.json())
    assert code_of(sell(shop)) == (409, "CHANGE_PENDING")
    assert len(shop.calls()) == 1


def test_a_repeated_key_gives_the_same_answer_and_sends_nothing(shop):
    headers = key()
    first = sell(shop, headers=headers)
    again = sell(shop, headers=headers)
    assert (again.status_code, again.json()) == (201, first.json())
    assert len(shop.calls()) == 1 and len(shop.stored(Sale)) == 1
    assert code_of(sell(shop, shop.codes[1], headers=headers)) == (409, "IDEMPOTENCY_MISMATCH")


# --- A pack that already has a sale ---


def test_a_second_sale_is_refused_by_the_contract_and_the_first_stays(shop):
    sell(shop)
    before = sale_rows(shop)
    shop.ledger.answer = refusal(409, "ALREADY_SOLD")
    assert code_of(sell(shop)) == (409, "ALREADY_SOLD")
    assert len(shop.calls()) == 2
    assert sale_rows(shop) == before
    assert state(shop) == ("SOLD", False)
    assert [sale["pending"] for sale in listed(shop)] == [False]


@pytest.mark.parametrize("found", ["SOLD", "REDEEMED"])
def test_reconcile_never_counts_a_second_sale(shop, found):
    """The ledger shows the pack sold, but by the first sale."""
    sell(shop)
    before = sale_rows(shop)
    shop.ledger.answer = LOST
    assert sell(shop).status_code == 202
    assert [sale["pending"] for sale in listed(shop)] == [False]  # that of the first
    assert shop.reconcile(on_ledger(found)) == 0
    first, second = transactions(shop)
    assert (first.status, second.status, second.error_code) == (
        "COMMITTED", "FAILED", "NOT_ON_LEDGER",
    )  # fmt: skip
    assert sale_rows(shop) == before
    assert state(shop) == ("SOLD", False)


def test_a_ledger_that_shows_a_recorded_sale_as_unsold_is_reported(shop, capsys):
    sell(shop)
    before = sale_rows(shop)
    shop.ledger.answer = LOST
    sell(shop)
    assert shop.reconcile(on_ledger("AT_PHARMACY")) == 1
    assert "MISMATCH" in capsys.readouterr().out
    assert sale_rows(shop) == before and state(shop) == ("SOLD", True)


# --- Reconcile ---


@pytest.mark.parametrize("found", ["SOLD", "REDEEMED"])
def test_reconcile_records_a_sale_that_the_ledger_holds(shop, found):
    shop.ledger.answer = LOST
    sell(shop)
    before = sale_rows(shop)
    assert shop.reconcile(on_ledger(found)) == 0
    asked = shop.calls()[1:]
    assert {(c.operation, c.args["unitId"]) for c in asked} == {("VerifyMedicine", shop.codes[0])}
    assert transactions(shop)[0].status == "COMMITTED"
    assert sale_rows(shop) == before and state(shop) == ("SOLD", False)


def test_reconcile_credits_a_sale_even_if_an_earlier_one_is_in_doubt(shop):
    """Whichever it is, the same pharmacy sold the pack: nobody else can. Left unsettled, the
    pack would stay locked and its buyer could not check it."""
    shop.ledger.answer = LOST
    sell(shop)
    assert shop.reconcile(on_ledger("AT_PHARMACY")) == 0
    shop.ledger.answer = LOST
    sell(shop)
    assert shop.reconcile(on_ledger("SOLD")) == 0
    assert [row.status for row in transactions(shop)] == ["FAILED", "COMMITTED"]
    assert state(shop) == ("SOLD", False)


def test_reconcile_drops_a_sale_that_the_ledger_does_not_hold(shop):
    shop.ledger.answer = LOST
    sell(shop)
    assert shop.reconcile(on_ledger("AT_PHARMACY")) == 0
    (row,) = transactions(shop)
    assert (row.status, row.error_code) == ("FAILED", "NOT_ON_LEDGER")
    assert shop.stored(Sale) == [] and state(shop) == ("AT_PHARMACY", False)


@pytest.mark.parametrize(
    "answer, said",
    [(on_ledger("IN_TRANSIT"), "MISMATCH"), (MISSING, "NOT_FOUND"), (stopped, "UNREACHABLE")],
)
def test_reconcile_leaves_a_sale_that_nothing_proves(shop, capsys, answer, said):
    shop.ledger.answer = LOST
    sell(shop)
    assert shop.reconcile(answer) == 1
    assert said in capsys.readouterr().out
    assert transactions(shop)[0].status == "PENDING"
    assert len(shop.stored(Sale)) == 1 and state(shop) == ("AT_PHARMACY", True)


# --- At the same moment ---


def test_two_sales_of_one_pack_at_the_same_moment(shop, monkeypatch):
    together(monkeypatch)
    answers = one_loses(shop, [partial(sell, shop) for _ in range(2)])
    assert sorted(code_of(a) for a in answers) == [(201, None), (409, "CHANGE_PENDING")]
    assert len(shop.stored(Sale)) == 1 and len(shop.calls()) == 1
    assert state(shop) == ("SOLD", False)
