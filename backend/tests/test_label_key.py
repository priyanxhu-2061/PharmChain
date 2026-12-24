"""Recording the manufacturer's label key on the ledger, once: python -m app.label_key"""

from contextlib import nullcontext

import httpx
import jwt
import pytest
from conftest import FakeLedger, refusal
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select

from app import label_key
from app.core import security
from app.models import AuditLog

READ, KEY, RECORD = "GetOrganisation", "labels/key", "SetLabelKey"
UNKNOWN = refusal(504, "COMMIT_UNKNOWN")


def public_pem() -> str:
    # As the gateway gives it, and as the contract wants it.
    key = ec.generate_private_key(ec.SECP256R1()).public_key()
    return key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode()


MINE, OTHER = public_pem(), public_pem()


class Peer:
    """The manufacturer's gateway, with a ledger behind it that remembers its key."""

    def __init__(self) -> None:
        self.recorded, self.status = "", "APPROVED"
        # What SetLabelKey answers, and whether the key gets onto the ledger all the same.
        self.answer, self.written = None, True

    def __call__(self, call) -> httpx.Response:
        if call.operation == KEY:
            return httpx.Response(200, json={"publicKey": MINE})
        if call.operation == READ:
            record = {"status": self.status, "labelPublicKey": self.recorded}
            return httpx.Response(200, json={"result": record, "txId": None})
        assert call.operation == RECORD
        if self.written:
            self.recorded = call.args["labelPublicKey"]
        if self.answer:
            return self.answer(call)
        return httpx.Response(200, json={"result": None, "txId": "tx-key"})


@pytest.fixture
def peer(db, monkeypatch, capsys):
    fake = FakeLedger()
    peer = fake.answer = Peer()
    monkeypatch.setattr(label_key, "Session", lambda engine: nullcontext(db))
    monkeypatch.setattr(label_key, "GatewayClient", fake.client)

    def run() -> tuple[int, str]:
        fake.calls.clear()
        code = label_key.main()
        return code, capsys.readouterr().out

    peer.run, peer.calls, peer.fake = run, fake.calls, fake
    return peer


def operations(peer) -> list[str]:
    return [call.operation for call in peer.calls]


def audited(db) -> list[tuple]:
    query = select(AuditLog.user_id, AuditLog.action, AuditLog.entity_type, AuditLog.entity_id)
    return [tuple(row) for row in db.execute(query)]


ENTRY = (None, "label_key.record", "organisation", "ManufacturerMSP")


def test_a_missing_key_is_recorded_once(peer, db):
    code, said = peer.run()
    assert (code, peer.recorded) == (0, MINE)
    assert "is now on the ledger" in said
    assert audited(db) == [ENTRY]
    # Again: nothing to do.
    code, said = peer.run()
    assert code == 0 and RECORD not in operations(peer)
    assert "already on the ledger" in said
    assert audited(db) == [ENTRY]


def test_every_call_has_a_token_of_its_own_for_the_command(peer):
    peer.run()
    tokens = [call.token for call in peer.calls]
    assert len(tokens) == len(set(tokens)) == 3
    for token in tokens:
        claims = jwt.decode(
            token, security.token_key().public_key(), ["ES256"], audience="medishield-gateway"
        )
        assert claims["sub"] == "service:label-key"
        assert (claims["org"], claims["role"]) == ("ManufacturerMSP", "MANUFACTURER")
    assert {call.msp_id for call in peer.calls} == {"ManufacturerMSP"}


def test_the_same_key_with_other_line_endings_is_the_same_key(peer):
    peer.recorded = MINE.replace("\n", "\r\n")
    code, _ = peer.run()
    assert code == 0 and RECORD not in operations(peer)


@pytest.mark.parametrize("recorded", [OTHER, "not a key"])
@pytest.mark.parametrize("status", ["APPROVED", "SUSPENDED"])
def test_another_key_is_never_replaced(peer, db, recorded, status):
    peer.recorded, peer.status = recorded, status
    code, said = peer.run()
    assert code == label_key.OTHER_KEY
    assert RECORD not in operations(peer) and peer.recorded == recorded
    assert "label-private.pem" in said
    assert audited(db) == []


def test_an_unknown_outcome_is_settled_by_reading_again(peer):
    peer.answer = UNKNOWN
    code, said = peer.run()
    assert code == 0 and "is now on the ledger" in said
    assert operations(peer).count(RECORD) == 1  # never sent twice
    assert operations(peer)[-1] == READ


def test_an_unknown_outcome_that_the_ledger_does_not_show_stops(peer, db):
    peer.answer, peer.written = UNKNOWN, False
    code, said = peer.run()
    assert code == label_key.NOT_DONE and "run up again" in said
    assert operations(peer).count(RECORD) == 1
    assert audited(db) == [ENTRY]  # the attempt
    # The next run finds it, if it was committed after all.
    peer.recorded = MINE
    assert peer.run()[0] == 0


def test_another_run_that_was_first_is_no_error(peer):
    peer.answer = refusal(409, "INVALID_STATE")
    assert peer.run()[0] == 0


def test_another_key_recorded_meanwhile_is_noticed(peer):
    def someone_else(call):
        peer.recorded = OTHER
        return refusal(409, "INVALID_STATE")(call)

    peer.answer = someone_else
    assert peer.run()[0] == label_key.OTHER_KEY


@pytest.mark.parametrize("status", ["PENDING", "SUSPENDED"])
def test_a_manufacturer_that_is_not_approved_only_gives_a_warning(peer, db, status):
    peer.status = status
    code, said = peer.run()
    assert code == 0 and "WARNING" in said and status in said
    assert RECORD not in operations(peer) and audited(db) == []


def test_a_suspension_while_it_is_sent_only_gives_a_warning(peer):
    def suspended(call):
        peer.status = "SUSPENDED"
        return refusal(403, "ORG_NOT_APPROVED")(call)

    peer.answer, peer.written = suspended, False
    code, said = peer.run()
    assert code == 0 and "WARNING" in said


def test_a_refusal_is_named(peer):
    peer.answer, peer.written = refusal(400, "INVALID_INPUT"), False
    code, said = peer.run()
    assert code == label_key.NOT_DONE and "INVALID_INPUT" in said


def test_a_gateway_without_a_key_is_named(peer):
    peer.fake.answer = refusal(409, "NO_LABEL_KEY")
    code, said = peer.run()
    assert code == label_key.NOT_DONE and "NO_LABEL_KEY" in said


def test_a_gateway_that_does_not_answer_stops(peer, db):
    def stopped(call):
        raise httpx.ConnectError("refused")

    peer.fake.answer = stopped
    code, said = peer.run()
    assert code == label_key.NOT_DONE and "could not be reached" in said
    assert audited(db) == []


def test_no_output_holds_a_key_or_a_token(peer):
    for recorded in ("", OTHER):
        peer.recorded = recorded
        _, said = peer.run()
        assert not any(call.token in said for call in peer.calls)
        assert MINE.splitlines()[1] not in said and OTHER.splitlines()[1] not in said
