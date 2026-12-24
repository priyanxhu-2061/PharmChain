"""What the client makes of each answer of a gateway (the table in the plan's Task 1)."""

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from app.services import ledger
from app.services.gateway import (
    URLS,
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


class Server:
    """A real HTTP server on this computer: what only a real connection can show."""

    def __init__(self) -> None:
        self.requests: list[tuple[int, str]] = []  # the caller's port and the path
        server = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"  # keeps a connection open unless the client closes

            def do_POST(self):
                server.requests.append((self.client_address[1], self.path))
                self.rfile.read(int(self.headers["content-length"]))
                body = b'{"result": null, "txId": "tx-1"}'
                self.send_response(200)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


@pytest.fixture
def servers(monkeypatch):
    """A gateway and a web proxy. The manufacturer's address points at the gateway."""
    gateway, proxy = Server(), Server()
    monkeypatch.setitem(URLS, "ManufacturerMSP", gateway.url)
    yield gateway, proxy
    for server in [gateway, proxy]:
        server.http.shutdown()
        server.http.server_close()


def test_a_proxy_setting_is_ignored(servers, monkeypatch):
    # A token must never go to a web proxy.
    gateway, proxy = servers
    for name in ["HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"]:
        monkeypatch.setenv(name, proxy.url)
    # Either would excuse this computer from the proxy, and the test would prove nothing.
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    GatewayClient().call("ManufacturerMSP", TOKEN, SUBMIT, ARGS)
    assert proxy.requests == []
    assert [path for _, path in gateway.requests] == [f"/operations/{SUBMIT}"]


def test_a_connection_is_not_used_twice(servers):
    # The gateway may have closed an idle one; a write sent on it would end as "unknown".
    gateway, _ = servers
    client = GatewayClient()
    for _ in range(2):
        client.call("ManufacturerMSP", TOKEN, SUBMIT, ARGS)
    assert len({port for port, _ in gateway.requests}) == 2


def test_an_organisation_without_a_gateway_is_refused_before_anything_is_sent():
    gateway = Gateway(httpx.Response(200, json={"result": None, "txId": "tx-1"}))
    client = GatewayClient(transport=httpx.MockTransport(gateway))
    with pytest.raises(LedgerRefused) as refused:
        client.call("RivalMSP", TOKEN, SUBMIT, ARGS)
    assert refused.value.code == "GATEWAY_ERROR" and gateway.requests == []


@pytest.mark.parametrize(
    "status, code",
    [
        (400, "INVALID_INPUT"),
        (403, "UNAUTHORISED"),
        (404, "NOT_FOUND"),
        (409, "ALREADY_EXISTS"),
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


# A read has one way out of all of these, so one of each kind is enough.
@pytest.mark.parametrize(
    "answer",
    [
        httpx.ReadTimeout("slow"),
        httpx.RemoteProtocolError("Server disconnected without sending a response."),
        error(500, "INTERNAL"),
        httpx.Response(200, text="not JSON"),
        error(504, "COMMIT_UNKNOWN", txId="tx-9"),
    ],
)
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


LABELS = [
    {
        "unitId": "secret-unit",
        "medicineCode": "PCM500",
        "batchNo": "B-1",
        "expiryDate": "2028-01-31",
    }
] * 2
PEM = "-----BEGIN PUBLIC KEY-----\nabc\n-----END PUBLIC KEY-----\n"


def label_call(answer, method: str = "sign_labels"):
    gateway = Gateway(answer)
    client = GatewayClient(transport=httpx.MockTransport(gateway))
    try:
        if method == "label_key":
            return client.label_key("ManufacturerMSP", TOKEN), gateway.requests[0]
        return client.sign_labels("ManufacturerMSP", TOKEN, LABELS), gateway.requests[0]
    finally:
        assert len(gateway.requests) == 1


def test_labels_are_signed_by_the_gateway_of_the_organisation():
    signed, request = label_call(httpx.Response(200, json={"signed": ["a.b", "c.d"]}))
    assert signed == ["a.b", "c.d"]
    assert (request.method, str(request.url)) == (
        "POST", "http://gateway-manufacturer:3000/labels/sign"
    )  # fmt: skip
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    assert json.loads(request.content) == {"labels": LABELS}


def test_the_label_key_is_read():
    key, request = label_call(httpx.Response(200, json={"publicKey": PEM}), "label_key")
    assert key == PEM
    assert (request.method, str(request.url)) == (
        "GET", "http://gateway-manufacturer:3000/labels/key"
    )  # fmt: skip


@pytest.mark.parametrize(
    "status, code",
    [
        (400, "INVALID_INPUT"),
        (403, "ROLE_NOT_ALLOWED"),
        (409, "NO_LABEL_KEY"),
        (409, "LABEL_KEY_MISMATCH"),
    ],
)
@pytest.mark.parametrize("method", ["sign_labels", "label_key"])
def test_a_refusal_of_labels_keeps_its_code(status, code, method):
    with pytest.raises(LedgerRefused) as refused:
        label_call(error(status, code), method)
    assert (refused.value.code, refused.value.message) == (code, f"about {code}")
    # What the API would tell its own caller.
    assert ledger.failure(refused.value.code, refused.value.message).status == status


@pytest.mark.parametrize("status, code", [(401, "INVALID_TOKEN"), (403, "WRONG_ORGANISATION")])
def test_a_configuration_fault_with_labels_is_hidden(status, code):
    with pytest.raises(LedgerRefused) as refused:
        label_call(error(status, code))
    assert refused.value.code == "GATEWAY_ERROR"


# Nothing is written to the ledger, so no outcome can be unknown.
@pytest.mark.parametrize(
    "answer",
    [
        *UNCLEAR,
        httpx.ConnectError("refused"),
        error(503, "LEDGER_UNAVAILABLE"),
        httpx.Response(200, json={"signed": ["a.b"]}),
        httpx.Response(200, json={"signed": ["a.b", 7]}),
        httpx.Response(200, json={"signed": "ab"}),
    ],
)
def test_labels_without_a_clear_answer_are_unavailable(answer, caplog):
    caplog.set_level(logging.DEBUG)
    with pytest.raises(LedgerUnavailable):
        label_call(answer)
    assert TOKEN not in caplog.text and "secret-unit" not in caplog.text


@pytest.mark.parametrize("answer", [httpx.Response(200, json={}), httpx.ReadTimeout("slow")])
def test_a_label_key_without_a_clear_answer_is_unavailable(answer):
    with pytest.raises(LedgerUnavailable):
        label_call(answer, "label_key")
