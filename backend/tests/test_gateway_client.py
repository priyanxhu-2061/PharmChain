"""What the client makes of each answer of a gateway (the table in the plan's Task 1)."""

import json
import logging

import httpx
import pytest

from app.services.gateway import (
    CommitUnknown,
    GatewayClient,
    GatewayResult,
    LedgerRefused,
    LedgerUnavailable,
)

SUBMIT, READ = "RegisterMedicineBatch", "GetBatch"
TOKEN = "secret-token"
ARGS = {"batchId": "secret-argument"}


class Gateway:
    """Answers every request the same way and remembers each one."""

    def __init__(self, answer) -> None:
        self.answer, self.requests = answer, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def call(answer, operation: str = SUBMIT, msp_id: str = "ManufacturerMSP"):
    gateway = Gateway(answer)
    client = GatewayClient(transport=httpx.MockTransport(gateway))
    try:
        return client.call(msp_id, TOKEN, operation, ARGS)
    finally:
        # Once, whatever happened: a submit that is sent twice could write twice.
        assert len(gateway.requests) == 1


def error(status: int, code: str, **more) -> httpx.Response:
    return httpx.Response(status, json={"code": code, "message": f"about {code}", **more})


@pytest.mark.parametrize(
    "msp_id, host",
    [
        ("RegulatorMSP", "gateway-regulator"),
        ("ManufacturerMSP", "gateway-manufacturer"),
        ("DistributorMSP", "gateway-distributor"),
        ("PharmacyMSP", "gateway-pharmacy"),
    ],
)
def test_each_organisation_has_its_own_gateway(msp_id, host):
    gateway = Gateway(httpx.Response(200, json={"result": None, "txId": "tx-1"}))
    client = GatewayClient(transport=httpx.MockTransport(gateway))
    assert client.call(msp_id, TOKEN, SUBMIT, ARGS) == GatewayResult(None, "tx-1")
    request = gateway.requests[0]
    assert str(request.url) == f"http://{host}:3000/operations/{SUBMIT}"
    assert request.method == "POST"
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    assert json.loads(request.content) == ARGS
    # As long as the sum of the gateway's own deadlines and more.
    assert request.extensions["timeout"]["read"] == 120


def test_a_read_returns_the_result_without_a_transaction():
    answer = httpx.Response(200, json={"result": {"dataHash": "abc"}, "txId": None})
    assert call(answer, READ) == GatewayResult({"dataHash": "abc"}, None)


def test_a_proxy_setting_is_ignored(monkeypatch):
    # A token must never go to a web proxy.
    for name in ["HTTP_PROXY", "http_proxy", "ALL_PROXY"]:
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    client = GatewayClient()
    assert client.http.trust_env is False


@pytest.mark.parametrize(
    "status, code",
    [
        (400, "INVALID_INPUT"),
        (400, "INVALID_EXPIRY"),
        (403, "UNAUTHORISED"),
        (403, "ORG_NOT_APPROVED"),
        (404, "NOT_FOUND"),
        (409, "ALREADY_EXISTS"),
        (409, "CONFLICT"),
        (409, "COMMIT_FAILED"),
    ],
)
@pytest.mark.parametrize("operation", [SUBMIT, READ])
def test_a_refusal_keeps_its_code_and_message(status, code, operation):
    with pytest.raises(LedgerRefused) as refused:
        call(error(status, code, txId="tx-1"), operation)
    assert (refused.value.code, refused.value.message) == (code, f"about {code}")


@pytest.mark.parametrize(
    "status, code",
    [(401, "INVALID_TOKEN"), (403, "WRONG_ORGANISATION"), (404, "UNKNOWN_OPERATION")],
)
@pytest.mark.parametrize("operation", [SUBMIT, READ])
def test_our_own_configuration_fault_is_hidden(status, code, operation, caplog):
    with pytest.raises(LedgerRefused) as refused:
        call(error(status, code), operation)
    assert refused.value.code == "GATEWAY_ERROR"
    assert code not in refused.value.message
    # Logged for us, without the token, the arguments or the gateway's words.
    assert code in caplog.text
    for secret in [TOKEN, "secret-argument", f"about {code}"]:
        assert secret not in caplog.text


@pytest.mark.parametrize("operation", [SUBMIT, READ])
def test_a_503_of_the_gateway_is_unavailable(operation):
    with pytest.raises(LedgerUnavailable):
        call(error(503, "LEDGER_UNAVAILABLE"), operation)


@pytest.mark.parametrize(
    "failure", [httpx.ConnectError("refused"), httpx.ConnectTimeout("slow"), httpx.PoolTimeout("")]
)
def test_a_connection_that_was_never_opened_is_unavailable(failure):
    with pytest.raises(LedgerUnavailable):
        call(failure)


UNCLEAR = [
    httpx.ReadTimeout("slow"),
    httpx.WriteTimeout("slow"),
    httpx.ReadError("reset"),
    httpx.WriteError("reset"),
    httpx.RemoteProtocolError("Server disconnected without sending a response."),
    error(500, "INTERNAL"),
    error(502, "BAD_GATEWAY"),
    error(503, "SOMETHING_ELSE"),
    httpx.Response(404, text="<html>"),
    httpx.Response(409, json=["not an object"]),
    httpx.Response(409, json={"message": "no code"}),
    httpx.Response(302, headers={"location": "http://elsewhere/"}),
    httpx.Response(200, text="not JSON"),
    httpx.Response(200, json={"txId": "tx-1"}),
]


@pytest.mark.parametrize("answer", UNCLEAR)
def test_a_submit_without_a_clear_answer_is_unknown(answer, caplog):
    caplog.set_level(logging.DEBUG)
    with pytest.raises(CommitUnknown) as unknown:
        call(answer)
    assert unknown.value.tx_id is None
    assert TOKEN not in caplog.text and "secret-argument" not in caplog.text


@pytest.mark.parametrize("answer", [*UNCLEAR, error(504, "COMMIT_UNKNOWN", txId="tx-9")])
def test_a_read_without_a_clear_answer_is_unavailable(answer):
    with pytest.raises(LedgerUnavailable):
        call(answer, READ)


def test_a_submit_answer_without_a_transaction_id_is_unknown():
    with pytest.raises(CommitUnknown):
        call(httpx.Response(200, json={"result": None, "txId": None}))


@pytest.mark.parametrize(
    "answer, tx_id",
    [
        (error(504, "COMMIT_UNKNOWN", txId="a" * 64), "a" * 64),
        (error(504, "COMMIT_UNKNOWN"), None),
        # It would not fit the column.
        (error(504, "COMMIT_UNKNOWN", txId="a" * 65), None),
        (error(504, "COMMIT_UNKNOWN", txId=7), None),
    ],
)
def test_a_504_carries_the_transaction_id(answer, tx_id):
    with pytest.raises(CommitUnknown) as unknown:
        call(answer)
    assert unknown.value.tx_id == tx_id
