"""Reads the text of a label and checks who signed it (design section 7). gateway/src/labels.ts
makes it, and docs/label-vectors.json fixes its form.

Anyone can send such a text, so nothing in it is trusted before the signature is checked.
"""

import base64
import json
import re
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.serialization import load_pem_public_key

MAX_LENGTH = 1000
# "<payload>.<signature>", both in base64url without padding.
FORM = re.compile(r"([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)")
KEYS = {"b", "e", "m", "o", "u", "v"}
# These two are looked up in the database, which refuses some text, such as a zero byte.
IDENTIFIER = re.compile(r"[A-Za-z0-9-]{1,64}")


@dataclass(frozen=True)
class Label:
    """What is printed."""

    batch_no: str
    expiry_date: str
    medicine_code: str
    # Of the manufacturer that is said to have signed it.
    msp_id: str
    unit_code: str


def parts(text: str) -> tuple[bytes, bytes] | None:
    """The payload and its signature of 64 bytes, or None."""
    match = FORM.fullmatch(text) if len(text) <= MAX_LENGTH else None
    if match is None:
        return None
    try:
        payload, signature = (
            base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)) for part in match.groups()
        )
    except ValueError:
        return None
    return (payload, signature) if len(signature) == 64 else None


def read(text: str) -> Label | None:
    """What the label says, or None if it is no label. It may still be forged: see signed_by()."""
    found = parts(text)
    if found is None:
        return None
    try:
        fields = json.loads(found[0].decode())
    except (ValueError, RecursionError):
        return None
    if not isinstance(fields, dict) or fields.keys() != KEYS:
        return None
    version = fields.pop("v")
    # true equals 1 in Python.
    if type(version) is not int or version != 1:
        return None
    if not all(isinstance(value, str) for value in fields.values()):
        return None
    if not all(IDENTIFIER.fullmatch(fields[key]) for key in "ou"):
        return None
    return Label(
        batch_no=fields["b"],
        expiry_date=fields["e"],
        medicine_code=fields["m"],
        msp_id=fields["o"],
        unit_code=fields["u"],
    )


def load_key(public_key_pem: object) -> ec.EllipticCurvePublicKey | None:
    try:
        key = load_pem_public_key(public_key_pem.encode())
    except (AttributeError, ValueError, UnsupportedAlgorithm):
        return None
    if isinstance(key, ec.EllipticCurvePublicKey) and isinstance(key.curve, ec.SECP256R1):
        return key
    return None


def usable(public_key_pem: object) -> bool:
    """Whether this is a public key that labels can be checked with."""
    return load_key(public_key_pem) is not None


def signed_by(text: str, public_key_pem: str) -> bool:
    found, key = parts(text), load_key(public_key_pem)
    if found is None or key is None:
        return False
    payload, signature = found
    # The label has r and s one after the other; the library wants them in DER.
    r, s = int.from_bytes(signature[:32]), int.from_bytes(signature[32:])
    try:
        key.verify(encode_dss_signature(r, s), payload, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        return False
    return True
