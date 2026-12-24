"""Passwords, session and gateway tokens, and the count of failed logins."""

import hashlib
import secrets
import threading
import uuid
from datetime import timedelta
from functools import lru_cache
from math import ceil
from time import monotonic, time

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from app.core.config import get_settings

# argon2-cffi's defaults: Argon2id, 64 MiB, three passes.
hasher = PasswordHasher()
# Each hash or check takes 64 MiB while it runs. Routes run in up to 40 threads, so a flood of
# logins could take 2.5 GiB; four at once take 256 MiB, and the others wait their turn.
ARGON2_AT_ONCE = 4
argon2_slots = threading.BoundedSemaphore(ARGON2_AT_ONCE)


def hash_password(password: str) -> str:
    with argon2_slots:
        return hasher.hash(password)


def password_matches(password_hash: str, password: str) -> bool:
    with argon2_slots:
        try:
            return hasher.verify(password_hash, password)
        except (VerificationError, InvalidHashError):
            return False


@lru_cache
def dummy_hash() -> str:
    """Checked when an email is unknown, so that the answer takes as long as for a known one."""
    return hash_password(secrets.token_urlsafe())


ISSUER = "medishield-api"
ALGORITHM = "ES256"
# The session token, which the browser holds and only the API accepts.
AUDIENCE = "medishield"
CLAIMS = ["sub", "org", "role", "admin", "csrf", "iat", "exp", "jti"]
LIFETIME = timedelta(minutes=15)
# The token the API sends to a gateway, which the API itself refuses. So a gateway never holds
# anything it could use as the user. The gateway checks the same values (gateway/src/token.ts).
GATEWAY_AUDIENCE = "medishield-gateway"
GATEWAY_LIFETIME = timedelta(minutes=2)


@lru_cache
def token_key() -> ec.EllipticCurvePrivateKey:
    """The signing key. Read at start, so that a wrong one stops the program there."""
    path = get_settings().token_private_key_path
    try:
        key = load_pem_private_key(path.read_bytes(), password=None) if path else None
    except (OSError, ValueError, TypeError, UnsupportedAlgorithm):
        key = None
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        raise SystemExit(
            "missing or invalid settings: TOKEN_PRIVATE_KEY_PATH (an unencrypted P-256 private key)"
        )
    return key


def password_mark(password_hash: str) -> str:
    # Part of jti: a new password gives a new hash, and so the API refuses the older tokens.
    # The gateways do not see the database: they accept an old token until it expires.
    # The hash is salted at random, so this digest tells a reader nothing about the password.
    return hashlib.sha256(password_hash.encode()).hexdigest()[:16]


def sign_token(audience: str, lifetime: timedelta, **claims) -> str:
    issued = int(time())
    claims |= {
        "iss": ISSUER,
        "aud": audience,
        "iat": issued,
        "exp": issued + int(lifetime.total_seconds()),
    }
    return jwt.encode(claims, token_key(), algorithm=ALGORITHM)


def create_token(
    user_id: uuid.UUID,
    msp_id: str,
    role: str,
    is_admin: bool,
    password_hash: str,
) -> tuple[str, str]:
    """A user's session token and its CSRF value."""
    jti = f"{uuid.uuid4()}.{password_mark(password_hash)}"
    csrf = secrets.token_urlsafe(32)
    token = sign_token(
        AUDIENCE, LIFETIME,
        sub=str(user_id), org=msp_id, role=role, admin=is_admin, csrf=csrf, jti=jti,
    )  # fmt: skip
    return token, csrf


def create_gateway_token(user_id: str, msp_id: str, role: str) -> str:
    """For one call to the gateway of "msp_id", made just before it. "user_id" is the user who
    asked, or a name such as "service:reconcile" when no user is signed in."""
    return sign_token(
        GATEWAY_AUDIENCE, GATEWAY_LIFETIME,
        sub=user_id, org=msp_id, role=role, jti=str(uuid.uuid4()),
    )  # fmt: skip


def read_token(token: str) -> dict | None:
    """The claims of a token that we signed and that is still valid, otherwise None."""
    try:
        claims = jwt.decode(
            token,
            token_key().public_key(),
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": CLAIMS},
        )
    except jwt.InvalidTokenError:
        return None
    # Like the gateway, never older than 15 minutes, whatever "exp" says.
    if time() - claims["iat"] > LIFETIME.total_seconds():
        return None
    return claims


class LoginAttempts:
    """Failed logins of the last 15 minutes, per address and email.

    Kept in this process's memory, so it suits one API process only, and a restart forgets it.
    """

    ALLOWED = 5
    WINDOW = 15 * 60

    def __init__(self, limit: int = 10_000) -> None:
        self.limit = limit  # the most address and email pairs kept
        self.failures: dict[tuple[str, str], list[float]] = {}
        # Routes run in several threads.
        self.lock = threading.Lock()

    def __len__(self) -> int:
        return len(self.failures)

    def count(self, address: str, email: str) -> int:
        """Counts an attempt as failed before the password is checked, so that many requests
        at once cannot all get through. Returns 0, or the seconds to wait."""
        key = (address, email)
        with self.lock:
            now = monotonic()
            recent = self._recent(self.failures.get(key, []), now)
            if len(recent) >= self.ALLOWED:
                return ceil(recent[0] + self.WINDOW - now)
            if key not in self.failures and len(self.failures) >= self.limit:
                self._make_room(now)
            self.failures[key] = [*recent, now]
            return 0

    def withdraw(self, address: str, email: str) -> None:
        """Takes back the newest count: that attempt met a fault of ours, not a wrong password."""
        key = (address, email)
        with self.lock:
            times = self.failures.get(key)
            if times:
                times.pop()
                if not times:
                    del self.failures[key]

    def clear(self, address: str, email: str) -> None:
        with self.lock:
            self.failures.pop((address, email), None)

    def _recent(self, times: list[float], now: float) -> list[float]:
        return [then for then in times if now - then < self.WINDOW]

    def _make_room(self, now: float) -> None:
        for key in [k for k, times in self.failures.items() if not self._recent(times, now)]:
            del self.failures[key]
        if len(self.failures) >= self.limit:
            # The fewest failures goes first (the oldest of those), so that a flood of new
            # emails does not free one that is already blocked.
            del self.failures[min(self.failures, key=lambda k: len(self.failures[k]))]
