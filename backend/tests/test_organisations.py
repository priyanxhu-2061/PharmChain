import uuid

import httpx
import pytest
from conftest import browser, log_in, make_user, refusal
from sqlalchemy import select

from app.models import AuditLog, BlockchainTransaction, Organisation

ORGANISATIONS = "/api/v1/organisations"
ALL = [
    ("RegulatorMSP", "REGULATOR"),
    ("ManufacturerMSP", "MANUFACTURER"),
    ("DistributorMSP", "DISTRIBUTOR"),
    ("PharmacyMSP", "PHARMACY"),
]
ACTIONS = [("approve", "ApproveOrganisation"), ("suspend", "SuspendOrganisation")]


def email(msp_id: str) -> str:
    return f"clerk@{msp_id.lower()}.medishield.example"


@pytest.fixture
def signed_in(app, db, ledger):
    """A function that gives a logged-in client of one organisation; all four exist."""
    for msp_id, role in ALL:
        make_user(db, email(msp_id), msp_id, role)

    def client(msp_id: str = "RegulatorMSP"):
        client = browser(app)
        log_in(client, email(msp_id))
        return client

    return client


def organisation_id(db, msp_id: str = "PharmacyMSP") -> str:
    return str(db.scalar(select(Organisation.id).where(Organisation.msp_id == msp_id)))


def key(value: uuid.UUID | None = None) -> dict:
    return {"Idempotency-Key": str(value or uuid.uuid4())}


def statuses(by_msp: dict):
    """An "answer" that knows the status of each organisation."""

    def answer(call):
        status = by_msp.get(call.args["mspId"])
        if status is None:
            return refusal(404, "NOT_FOUND")(call)
        return httpx.Response(200, json={"result": {"status": status}, "txId": None})

    return answer


@pytest.mark.parametrize("msp_id", [msp_id for msp_id, _ in ALL])
def test_every_role_sees_names_and_ledger_status(signed_in, db, ledger, msp_id):
    ledger.answer = statuses(
        {"RegulatorMSP": "APPROVED", "ManufacturerMSP": "SUSPENDED", "DistributorMSP": "PENDING"}
    )
    response = signed_in(msp_id).get(ORGANISATIONS)
    assert response.status_code == 200
    assert [(each["mspId"], each["role"], each["ledgerStatus"]) for each in response.json()] == [
        ("DistributorMSP", "DISTRIBUTOR", "PENDING"),
        ("ManufacturerMSP", "MANUFACTURER", "SUSPENDED"),
        # Not registered on the ledger.
        ("PharmacyMSP", "PHARMACY", None),
        ("RegulatorMSP", "REGULATOR", "APPROVED"),
    ]
    assert response.json()[0] == {
        "id": organisation_id(db, "DistributorMSP"),
        "name": "DistributorMSP",
        "mspId": "DistributorMSP",
        "role": "DISTRIBUTOR",
        "ledgerStatus": "PENDING",
    }
    # Through the caller's own gateway.
    assert {(call.msp_id, call.operation) for call in ledger.calls} == {(msp_id, "GetOrganisation")}


def test_the_status_is_read_from_the_ledger_and_not_stored(signed_in, ledger):
    client = signed_in()
    for status in ["APPROVED", "SUSPENDED"]:
        ledger.answer = statuses(dict.fromkeys(dict(ALL), status))
        assert {each["ledgerStatus"] for each in client.get(ORGANISATIONS).json()} == {status}
    assert len(ledger.calls) == 8
    assert not [c.name for c in Organisation.__table__.columns if "status" in c.name]


def test_with_the_ledger_stopped_the_names_are_still_shown(signed_in, ledger):
    def stopped(call):
        raise httpx.ConnectError("refused")

    ledger.answer = stopped
    response = signed_in().get(ORGANISATIONS)
    assert response.status_code == 200
    assert [each["ledgerStatus"] for each in response.json()] == [None] * 4
    # One try is enough: each could take as long as a timeout.
    assert len(ledger.calls) == 1


def test_our_own_fault_on_a_read_is_a_502(signed_in, ledger):
    ledger.answer = refusal(401, "INVALID_TOKEN")
    response = signed_in().get(ORGANISATIONS)
    assert (response.status_code, response.json()["code"]) == (502, "GATEWAY_ERROR")


def test_the_list_comes_in_pages(signed_in, ledger):
    response = signed_in().get(f"{ORGANISATIONS}?limit=2&offset=1")
    assert [each["mspId"] for each in response.json()] == ["ManufacturerMSP", "PharmacyMSP"]
    assert len(ledger.calls) == 2


@pytest.mark.parametrize("action, operation", ACTIONS)
def test_the_regulator_approves_and_suspends(signed_in, db, ledger, action, operation):
    client, target = signed_in(), organisation_id(db)
    response = client.post(f"{ORGANISATIONS}/{target}/{action}", headers=key())
    assert response.status_code == 200
    assert response.json() == {"organisationId": target, "status": "COMMITTED", "txId": "tx-1"}
    (call,) = ledger.calls
    assert (call.msp_id, call.operation, call.args) == (
        "RegulatorMSP", operation, {"mspId": "PharmacyMSP"},
    )  # fmt: skip
    row = db.scalars(select(BlockchainTransaction)).one()
    assert (row.function_name, row.entity_type, row.entity_id, row.status) == (
        operation, "organisation", target, "COMMITTED",
    )  # fmt: skip
    log = db.scalars(select(AuditLog)).one()
    assert (log.action, log.entity_id) == (f"organisation.{action}", target)


@pytest.mark.parametrize("msp_id", [msp_id for msp_id, _ in ALL[1:]])
@pytest.mark.parametrize("action", ["approve", "suspend"])
def test_only_the_regulator_approves_or_suspends(signed_in, db, ledger, msp_id, action):
    response = signed_in(msp_id).post(
        f"{ORGANISATIONS}/{organisation_id(db)}/{action}", headers=key()
    )
    assert (response.status_code, response.json()["code"]) == (403, "FORBIDDEN")
    assert ledger.calls == [] and db.scalars(select(BlockchainTransaction)).all() == []


def test_invalid_state_from_the_contract_gives_409(signed_in, db, ledger):
    ledger.answer = refusal(409, "INVALID_STATE")
    client, headers = signed_in(), key()
    url = f"{ORGANISATIONS}/{organisation_id(db)}/approve"
    for _ in range(2):
        response = client.post(url, headers=headers)
        assert (response.status_code, response.json()["code"]) == (409, "INVALID_STATE")
    assert len(ledger.calls) == 1
    row = db.scalars(select(BlockchainTransaction)).one()
    assert (row.status, row.error_code) == ("FAILED", "INVALID_STATE")


def test_an_unknown_commit_of_an_approval_returns_202(signed_in, db, ledger):
    ledger.answer = refusal(504, "COMMIT_UNKNOWN", txId="tx-lost")
    target = organisation_id(db)
    response = signed_in().post(f"{ORGANISATIONS}/{target}/approve", headers=key())
    assert response.status_code == 202
    assert response.json() == {"organisationId": target, "status": "PENDING", "txId": "tx-lost"}


@pytest.mark.parametrize("other", ["another organisation", "another action"])
def test_one_key_cannot_serve_two_requests(signed_in, db, ledger, other):
    client, headers = signed_in(), key()
    client.post(f"{ORGANISATIONS}/{organisation_id(db)}/approve", headers=headers)
    if other == "another action":
        url = f"{ORGANISATIONS}/{organisation_id(db)}/suspend"
    else:
        url = f"{ORGANISATIONS}/{organisation_id(db, 'DistributorMSP')}/approve"
    response = client.post(url, headers=headers)
    assert (response.status_code, response.json()["code"]) == (409, "IDEMPOTENCY_MISMATCH")
    assert len(ledger.calls) == 1


def test_a_key_belongs_to_the_organisation_that_used_it(signed_in, db, ledger):
    shared = uuid.uuid4()
    client = signed_in()
    # What another organisation did with this key earlier.
    maker = db.scalar(select(Organisation.id).where(Organisation.msp_id == "ManufacturerMSP"))
    db.add(
        BlockchainTransaction(
            function_name="RegisterMedicineBatch",
            entity_type="medicine_batch",
            entity_id=str(uuid.uuid4()),
            idempotency_key=uuid.uuid5(maker, str(shared)),
            request_hash="0" * 64,
            status="FAILED",
            error_code="ALREADY_EXISTS",
        )
    )
    db.commit()
    response = client.post(f"{ORGANISATIONS}/{organisation_id(db)}/approve", headers=key(shared))
    # As if the key were new.
    assert (response.status_code, response.json()["status"]) == (200, "COMMITTED")
    assert len(ledger.calls) == 1


@pytest.mark.parametrize("headers, status", [({}, 400), (None, 404)])
def test_a_bad_approval_reaches_no_ledger(signed_in, db, ledger, headers, status):
    target = organisation_id(db) if headers == {} else uuid.uuid4()
    response = signed_in().post(
        f"{ORGANISATIONS}/{target}/approve", headers=key() if headers is None else headers
    )
    assert response.status_code == status
    assert ledger.calls == [] and db.scalars(select(BlockchainTransaction)).all() == []
