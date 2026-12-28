"""Reading a label and checking its signature, with the examples that the gateway is tested with."""

import base64
import json

import pytest
from conftest import BACKEND
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.core import labels

VECTORS = json.loads((BACKEND.parent / "docs" / "label-vectors.json").read_text())["vectors"]
FIELDS = json.loads(VECTORS[0]["payload"])
SIGNATURE = VECTORS[0]["signature"]
each_vector = pytest.mark.parametrize("vector", VECTORS, ids=lambda vector: vector["name"])


def encoded(content: bytes) -> str:
    return base64.urlsafe_b64encode(content).decode().rstrip("=")


def label(payload: str | bytes, signature: str = SIGNATURE) -> str:
    content = payload.encode() if isinstance(payload, str) else payload
    return f"{encoded(content)}.{signature}"


@each_vector
def test_a_label_is_read(vector):
    fields = json.loads(vector["payload"])
    assert labels.read(label(vector["payload"], vector["signature"])) == labels.Label(
        batch_no=fields["b"],
        expiry_date=fields["e"],
        medicine_code=fields["m"],
        msp_id=fields["o"],
        unit_code=fields["u"],
    )


@each_vector
def test_only_the_right_signature_is_accepted(vector):
    key = vector["publicKey"]
    assert labels.signed_by(label(vector["payload"], vector["signature"]), key) is True
    assert labels.signed_by(label(vector["payload"], vector["invalidSignature"]), key) is False
    changed = vector["payload"].replace('"v":1', '"v":2')
    assert labels.signed_by(label(changed, vector["signature"]), key) is False


def test_the_bytes_as_printed_are_what_is_signed():
    """The same record written with a space is another text, which nobody signed."""
    spaced = VECTORS[0]["payload"].replace(",", ", ")
    assert labels.read(label(spaced)) == labels.read(label(VECTORS[0]["payload"]))
    assert labels.signed_by(label(spaced), VECTORS[0]["publicKey"]) is False


@pytest.mark.parametrize(
    "text",
    [
        "",
        ".",
        "no-dot",
        f".{SIGNATURE}",
        encoded(VECTORS[0]["payload"].encode()) + ".",
        label(VECTORS[0]["payload"]) + ".more",
        label(VECTORS[0]["payload"]) + "\n",
        label(VECTORS[0]["payload"]) + "==",
        " " + label(VECTORS[0]["payload"]),
        f"a+b/.{SIGNATURE}",
        f"é.{SIGNATURE}",
        f"\ud800.{SIGNATURE}",
        # Five characters can never be base64.
        f"abcde.{SIGNATURE}",
        label("not json"),
        label("[" * 700),
        label("[]"),
        label("null"),
        label(b"\xff\xfe"),
        label(VECTORS[0]["payload"].encode("utf-16")),
        label(VECTORS[0]["payload"], "AAAA"),
        "A" * 1001,
    ],
)
def test_other_text_is_no_label(text):
    assert labels.read(text) is None
    assert labels.signed_by(text, VECTORS[0]["publicKey"]) is False


@pytest.mark.parametrize(
    "change",
    [
        {"x": "more"},
        {"v": 2},
        {"v": "1"},
        {"v": True},
        {"v": 1.0},
        {"v": None},
        {"b": 7},
        {"e": None},
        {"m": ["PCM500"]},
        # These two are looked up in the database, which refuses some text.
        {"o": ""},
        {"o": "A\u0000"},
        {"o": "\ud800"},
        {"u": "A" * 65},
        {"u": "A B"},
    ],
)
def test_a_record_with_other_content_is_no_label(change):
    assert labels.read(label(json.dumps(FIELDS | change))) is None


@pytest.mark.parametrize("missing", sorted(FIELDS))
def test_a_record_without_a_field_is_no_label(missing):
    fields = {name: value for name, value in FIELDS.items() if name != missing}
    assert labels.read(label(json.dumps(fields))) is None


def test_a_label_has_at_most_1000_characters():
    def of_length(length: int) -> str:
        # Four characters for every three bytes, and the dot and the signature.
        fields = FIELDS | {"b": ""}
        start = len(json.dumps(fields))
        payload = json.dumps(fields | {"b": "b" * ((length - 87) * 3 // 4 - start)})
        return label(payload)

    longest = of_length(1000)
    assert len(longest) in (999, 1000) and labels.read(longest) is not None
    longer = of_length(1004)
    assert len(longer) > 1000 and labels.read(longer) is None


def pem(key) -> str:
    return (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )


def test_only_a_p256_key_is_usable():
    assert labels.usable(VECTORS[0]["publicKey"]) is True
    other_curve = pem(ec.generate_private_key(ec.SECP384R1()))
    for key in (other_curve, "", "text", "\ud800", None, 7):
        assert labels.usable(key) is False
    assert labels.signed_by(label(VECTORS[0]["payload"]), other_curve) is False


def test_a_signature_in_the_other_usual_form_is_refused():
    """DER, which most libraries make. Labels have r and s, 32 bytes each."""
    key = ec.generate_private_key(ec.SECP256R1())
    payload = VECTORS[0]["payload"]
    der = key.sign(payload.encode(), ec.ECDSA(hashes.SHA256()))
    assert labels.signed_by(label(payload, encoded(der)), pem(key)) is False
