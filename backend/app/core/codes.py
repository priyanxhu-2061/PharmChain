"""Unit IDs, scratch codes and the pepper that turns a scratch code into its verifier.

A scratch code is a secret of the pack. Only its verifier is stored, which says whether a code is
right. Trying all 2**50 codes against one needs the pepper too, so whoever has both could.
"""

import base64
import hmac
import secrets
from functools import lru_cache

from app.core.config import get_settings

# 32 characters, without the pairs that look alike (0 and O, 1 and I).
ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
# The version of the pepper in use, stored with each verifier.
KEY_VERSION = 1
# Of the reference of a check, which has the same alphabet. It is no secret.
REFERENCE_LENGTH = 8


def new_unit_code() -> str:
    """128 random bits, as 26 letters and digits."""
    return base64.b32encode(secrets.token_bytes(16)).decode().rstrip("=")


def new_scratch_code() -> str:
    """50 random bits, as printed: XXXXX-XXXXX."""
    characters = "".join(secrets.choice(ALPHABET) for _ in range(10))
    return f"{characters[:5]}-{characters[5:]}"


def normalise(code: str) -> str:
    return code.replace(" ", "").replace("-", "").upper()


def well_formed(code: str) -> bool:
    typed = normalise(code)
    return len(typed) == 10 and set(typed) <= set(ALPHABET)


def verifier(pepper: bytes, unit_code: str, code: str) -> bytes:
    """What is stored for a code. Compare two of them with hmac.compare_digest."""
    return hmac.digest(pepper, f"{unit_code}:{normalise(code)}".encode(), "sha256")


def check_value(pepper: bytes) -> bytes:
    """Stored to notice another pepper later. It has no colon, so it is no unit's verifier."""
    return hmac.digest(pepper, b"medishield pepper check value", "sha256")


@lru_cache
def pepper() -> bytes:
    """Read at start, so that a missing one stops the program there. Whether it is the one of
    this database: services/units.py."""
    path = get_settings().pepper_path
    try:
        content = path.read_bytes().strip() if path else b""
    except OSError:
        content = b""
    if len(content) < 32:
        raise SystemExit("missing or invalid settings: PEPPER_PATH (at least 32 random bytes)")
    return content
