"""Logging in and out, the session cookie, tokens and CSRF."""

import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from time import sleep, time
from typing import Annotated

import jwt
import pytest
from argon2 import PasswordHasher, Type
from conftest import PASSWORD, PRODUCTION_HASHER, browser, log_in, make_user
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, require_role
from app.core import security
from app.core.db import get_session
from app.models import User

EMAIL = "admin@manufacturer.medishield.example"
LOGIN = "/api/v1/auth/login"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/auth/me"
COOKIE = "medishield_session"


@pytest.fixture
def admin(db):
    return make_user(db, EMAIL, is_admin=True)


def wrong(client, email=EMAIL, password="wrong-password-1"):
    return client.post(LOGIN, json={"email": email, "password": password})


def test_login_sets_a_locked_down_cookie_and_keeps_the_token_out_of_the_body(client, admin):
    response = log_in(client, EMAIL)
    assert response.status_code == 200
    token = client.cookies[COOKIE]
    attributes = {part.strip().lower() for part in response.headers["set-cookie"].split(";")[1:]}
    assert {"httponly", "secure", "samesite=strict", "max-age=900", "path=/"} <= attributes
    assert token not in response.text
    body = response.json()
    assert set(body) == {"user", "csrfToken"}
    assert body["user"] == {
        "id": str(admin.id),
        "email": EMAIL,
        "organisationId": str(admin.organisation_id),
        "mspId": "ManufacturerMSP",
        "role": "MANUFACTURER",
        "isAdmin": True,
        "isActive": True,
    }


def test_the_token_has_what_the_gateway_asks_for(client, admin):
    csrf = log_in(client, EMAIL).json()["csrfToken"]
    token = client.cookies[COOKIE]
    assert jwt.get_unverified_header(token)["alg"] == "ES256"
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["iss"] == "medishield-api" and claims["aud"] == "medishield"
    assert (claims["sub"], claims["org"], claims["role"], claims["admin"], claims["csrf"]) == (
        str(admin.id), "ManufacturerMSP", "MANUFACTURER", True, csrf
    )  # fmt: skip
    assert claims["exp"] - claims["iat"] == 900
    assert claims["jti"]


def test_me_returns_the_same_body_as_login(client, admin):
    body = log_in(client, EMAIL).json()
    assert client.get(ME).json() == body


def test_an_email_typed_in_mixed_case_logs_in(client, admin):
    assert log_in(client, "Admin@Manufacturer.MediShield.Example").status_code == 200


def test_wrong_password_unknown_email_and_inactive_user_answer_alike(client, db, admin):
    make_user(db, "gone@medishield.example", is_active=False)
    answers = [
        wrong(client),
        wrong(client, "nobody@medishield.example"),
        log_in(client, "gone@medishield.example"),  # the right password
    ]
    assert [a.status_code for a in answers] == [401, 401, 401]
    assert answers[0].json() == answers[1].json() == answers[2].json()
    assert all("set-cookie" not in a.headers for a in answers)


@pytest.mark.parametrize("email", [EMAIL, "nobody@medishield.example"])
def test_every_attempt_runs_one_password_check(client, admin, monkeypatch, email):
    # So that the time taken does not show which emails exist.
    checked = []

    class Counting(PasswordHasher):
        def verify(self, hash, password):
            checked.append(hash)
            return super().verify(hash, password)

    monkeypatch.setattr(security, "hasher", Counting(time_cost=1, memory_cost=8))
    wrong(client, email)
    assert len(checked) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"email": EMAIL, "password": "x" * 129},
        {"email": EMAIL, "password": ""},
        {"email": EMAIL, "password": "\ud800" * 12},  # not text that can be hashed
        {"email": "a\x00@medishield.example", "password": PASSWORD},
        {"email": EMAIL, "password": PASSWORD, "organisationId": "1"},
    ],
)
def test_login_refuses_input_that_is_not_valid(client, admin, body):
    # As text, because the client itself could not encode every one of these.
    headers = {"content-type": "application/json"}
    response = client.post(LOGIN, content=json.dumps(body), headers=headers)
    assert (response.status_code, response.json()["code"]) == (400, "INVALID_INPUT")


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(security, "monotonic", lambda: now[0])
    return now


def test_the_sixth_attempt_after_five_failures_gives_429(client, admin, clock):
    assert [wrong(client).status_code for _ in range(5)] == [401] * 5
    clock[0] += 100
    blocked = log_in(client, EMAIL)  # even with the right password
    assert (blocked.status_code, blocked.json()["code"]) == (429, "TOO_MANY_ATTEMPTS")
    assert blocked.headers["retry-after"] == "800"
    assert COOKIE not in client.cookies
    # Another letter case is the same email.
    assert wrong(client, EMAIL.upper()).status_code == 429
    clock[0] += 800
    assert log_in(client, EMAIL).status_code == 200


def test_a_success_clears_the_count(client, admin):
    for _ in range(4):
        wrong(client)
    assert log_in(client, EMAIL).status_code == 200
    assert [wrong(client).status_code for _ in range(5)] == [401] * 5


def test_attempts_are_counted_per_address_and_email(app, client, db, admin):
    make_user(db, "other@medishield.example")
    for _ in range(5):
        wrong(client)
    assert log_in(client, "other@medishield.example").status_code == 200
    elsewhere = browser(app)
    elsewhere._transport.client = ("10.0.0.9", 50000)
    assert log_in(elsewhere, EMAIL).status_code == 200


def test_a_forwarded_address_is_not_believed(client, admin):
    for number in range(5):
        client.headers["X-Forwarded-For"] = f"10.0.0.{number}"
        wrong(client)
    client.headers["X-Forwarded-For"] = "10.0.0.99"
    assert wrong(client).status_code == 429


def test_endless_emails_do_not_fill_memory_or_free_a_blocked_one(clock):
    attempts = security.LoginAttempts(limit=100)
    for _ in range(5):
        attempts.count("1.2.3.4", "target@medishield.example")
    for number in range(1000):
        attempts.count("1.2.3.4", f"{number}@medishield.example")
    assert len(attempts) == 100
    assert attempts.count("1.2.3.4", "target@medishield.example") > 0  # still has to wait


def test_old_counts_are_dropped_first(clock):
    attempts = security.LoginAttempts(limit=3)
    for _ in range(5):
        attempts.count("a", "old@medishield.example")
    clock[0] += 901
    for number in range(3):
        attempts.count("a", f"{number}@medishield.example")
    assert len(attempts) == 3


def unreachable_database(app):
    """Makes every request's session fail to connect, until the returned function is called."""
    working = app.dependency_overrides[get_session]
    broken = create_engine("postgresql+psycopg://u@127.0.0.1:1/none")

    def session_for_request():
        with Session(broken) as session:
            yield session

    app.dependency_overrides[get_session] = session_for_request
    return lambda: app.dependency_overrides.update({get_session: working})


def test_logins_that_fail_on_a_server_fault_are_not_counted(app, admin):
    client = TestClient(app, base_url="https://testserver", raise_server_exceptions=False)
    repair = unreachable_database(app)
    assert [log_in(client, EMAIL).status_code for _ in range(7)] == [503] * 7
    repair()
    assert log_in(client, EMAIL).status_code == 200


def test_a_server_fault_does_not_erase_earlier_failures(app, admin):
    client = TestClient(app, base_url="https://testserver", raise_server_exceptions=False)
    assert [wrong(client).status_code for _ in range(4)] == [401] * 4
    repair = unreachable_database(app)
    assert wrong(client).status_code == 503
    repair()
    assert [wrong(client).status_code for _ in range(2)] == [401, 429]


def test_only_a_few_passwords_are_hashed_at_once(monkeypatch):
    # Each takes 64 MiB, so their number sets how much memory a flood of logins can use.
    running, most, lock = [0], [0], threading.Lock()

    class Slow:
        def work(self, *args):
            with lock:
                running[0] += 1
                most[0] = max(most[0], running[0])
            sleep(0.05)
            with lock:
                running[0] -= 1
            return True

        hash = verify = work

    monkeypatch.setattr(security, "hasher", Slow())
    calls = [
        partial(security.hash_password, "x"),
        partial(security.password_matches, "hash", "x"),
    ] * 8
    with ThreadPoolExecutor(len(calls)) as pool:
        list(pool.map(lambda call: call(), calls))
    assert most[0] == security.ARGON2_AT_ONCE


def test_no_transaction_is_open_while_a_password_is_worked_on(client, db, admin, monkeypatch):
    # A request that waits its turn for Argon2 must not hold a database connection.
    open_during = []

    class Watching(PasswordHasher):
        def hash(self, password, **options):
            open_during.append(db.in_transaction())
            return super().hash(password, **options)

        def verify(self, hash, password):
            open_during.append(db.in_transaction())
            return super().verify(hash, password)

    monkeypatch.setattr(security, "hasher", Watching(time_cost=1, memory_cost=8, parallelism=1))
    assert log_in(client, EMAIL).status_code == 200
    new = {"email": "new@medishield.example", "password": PASSWORD}
    created = client.post("/api/v1/users", json=new)
    assert created.status_code == 201
    url = f"/api/v1/users/{created.json()['id']}"
    assert client.patch(url, json={"password": PASSWORD}).status_code == 200
    assert open_during == [False] * 3


def test_passwords_are_hashed_with_argon2id_at_a_real_cost():
    assert PRODUCTION_HASHER.type is Type.ID
    # OWASP's minimum: 19 MiB and two passes.
    assert PRODUCTION_HASHER.memory_cost >= 19456 and PRODUCTION_HASHER.time_cost >= 2
    assert PRODUCTION_HASHER.hash(PASSWORD).startswith("$argon2id$")


def test_logout_clears_the_cookie(client, admin):
    log_in(client, EMAIL)
    response = client.post(LOGOUT)
    assert response.status_code == 204
    cookie = response.headers["set-cookie"].lower()
    assert "max-age=0" in cookie and "secure" in cookie and "httponly" in cookie
    assert COOKIE not in client.cookies
    assert client.get(ME).status_code == 401


def forged(admin, **changes) -> str:
    """A token like a real one, with something wrong."""
    token, _ = security.create_token(
        admin.id, "ManufacturerMSP", "MANUFACTURER", True, admin.password_hash
    )
    claims = jwt.decode(token, options={"verify_signature": False}) | changes
    claims = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(claims, security.token_key(), algorithm="ES256")


@pytest.mark.parametrize(
    "changes",
    [
        {"iss": "someone-else"},
        {"aud": "someone-else"},
        {"aud": "medishield-gateway"},
        {"sub": "service:reconcile"},
        {"sub": "00000000-0000-0000-0000-000000000000"},
        {"exp": None},
        {"csrf": None},
        {"jti": None},
    ],
)
def test_a_token_that_is_not_ours_gives_401(client, admin, changes):
    client.cookies.set(COOKIE, forged(admin, **changes))
    assert client.get(ME).status_code == 401


def test_every_route_refuses_a_gateway_token(app, client, admin):
    # Even a gateway token of a real, active admin: it is for the gateways only.
    token = security.create_gateway_token(str(admin.id), "ManufacturerMSP", "MANUFACTURER")
    client.cookies.set(COOKIE, token)
    client.headers["X-CSRF-Token"] = "anything"
    public = {
        ("get", "/api/v1/health"),
        ("post", LOGIN),
        ("get", "/api/v1/verify/offline-bundle"),
        ("post", "/api/v1/verify/redeem"),
        ("post", "/api/v1/verify/scan"),
    }
    routes = [
        (method, path)
        for path, methods in app.openapi()["paths"].items()
        for method in methods
        if (method, path) not in public
    ]
    assert len(routes) > 10
    for method, path in routes:
        url = re.sub(r"{[^}]+}", "00000000-0000-0000-0000-000000000000", path)
        response = client.request(method.upper(), url)
        assert (response.status_code, response.json()["code"]) == (401, "NOT_AUTHENTICATED"), path


def test_a_signed_in_user_carries_no_token():
    assert "token" not in CurrentUser.__dataclass_fields__


def test_the_forged_tokens_above_differ_only_in_what_they_say(client, admin):
    client.cookies.set(COOKIE, forged(admin))
    assert client.get(ME).status_code == 200


def test_an_expired_token_gives_401(client, admin):
    issued = int(time()) - 901
    client.cookies.set(COOKIE, forged(admin, iat=issued, exp=issued + 900))
    response = client.get(ME)
    assert (response.status_code, response.json()["code"]) == (401, "NOT_AUTHENTICATED")


def test_a_long_lived_token_is_still_refused_after_15_minutes(client, admin):
    iat = int(jwt.decode(forged(admin), options={"verify_signature": False})["iat"])
    client.cookies.set(COOKIE, forged(admin, iat=iat - 901, exp=iat + 3600))
    assert client.get(ME).status_code == 401


def test_without_a_cookie_gives_401(client, admin):
    assert client.get(ME).status_code == 401
    assert client.post(LOGOUT).status_code == 401


@pytest.mark.parametrize("header", [None, "", "wrong", "caf\u00e9".encode("latin-1")])
def test_a_change_without_the_right_csrf_header_is_refused(client, db, admin, header):
    log_in(client, EMAIL)
    del client.headers["X-CSRF-Token"]
    headers = {} if header is None else {"X-CSRF-Token": header}
    response = client.post(
        "/api/v1/users",
        json={"email": "new@medishield.example", "password": PASSWORD},
        headers=headers,
    )
    assert (response.status_code, response.json()["code"]) == (403, "CSRF_FAILED")
    assert db.scalars(select(User.email)).all() == [EMAIL]


def test_a_csrf_token_from_another_session_is_refused(app, client, admin):
    other = browser(app)
    log_in(other, EMAIL)
    log_in(client, EMAIL)
    client.headers["X-CSRF-Token"] = other.headers["X-CSRF-Token"]
    assert client.post(LOGOUT).status_code == 403
    assert client.get(ME).status_code == 200  # still logged in


def test_a_get_needs_no_csrf_header(client, admin):
    log_in(client, EMAIL)
    del client.headers["X-CSRF-Token"]
    assert client.get(ME).status_code == 200
    assert client.get("/api/v1/users").status_code == 200


def test_a_deactivated_user_is_refused_on_the_next_request(client, db, admin):
    log_in(client, EMAIL)
    admin.is_active = False
    db.commit()
    assert client.get(ME).status_code == 401


def test_a_new_password_ends_open_sessions(client, db, admin):
    log_in(client, EMAIL)
    admin.password_hash = security.hasher.hash("another-password-1")
    db.commit()
    assert client.get(ME).status_code == 401


def test_a_role_guard_lets_only_the_named_roles_through(app, client, db, admin):
    make_user(db, "shop@medishield.example", "PharmacyMSP", "PHARMACY")

    @app.get("/test/manufacturers")
    def only(user: Annotated[CurrentUser, Depends(require_role("MANUFACTURER"))]):
        return {"msp": user.msp_id, "shown": repr(user)}

    log_in(client, EMAIL)
    allowed = client.get("/test/manufacturers").json()
    assert allowed["msp"] == "ManufacturerMSP"
    # A printed user must not carry the token into a log.
    assert client.cookies[COOKIE] not in allowed["shown"]
    assert client.headers["X-CSRF-Token"] not in allowed["shown"]
    log_in(client, "shop@medishield.example")
    refused = client.get("/test/manufacturers")
    assert (refused.status_code, refused.json()["code"]) == (403, "FORBIDDEN")
