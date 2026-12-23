"""User management by an organisation's admin, and the seed command."""

import re
import uuid
from contextlib import nullcontext
from pathlib import Path

import pytest
from conftest import PASSWORD, browser, log_in, make_user
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import seed
from app.models import AuditLog, Organisation, Role, User

ADMIN = "admin@manufacturer.medishield.example"
CLERK = "clerk@manufacturer.medishield.example"
OUTSIDER = "admin@pharmacy.medishield.example"
USERS = "/api/v1/users"
NEW = {"email": "new@manufacturer.medishield.example", "password": "a-new-password"}


@pytest.fixture
def people(db):
    return {
        "admin": make_user(db, ADMIN, is_admin=True),
        "clerk": make_user(db, CLERK),
        "outsider": make_user(db, OUTSIDER, "PharmacyMSP", "PHARMACY", is_admin=True),
    }


@pytest.fixture
def admin(client, people):
    log_in(client, ADMIN)
    return client


def snapshot(db):
    """Everything a refused request must leave as it was."""
    users = db.execute(
        select(User.email, User.password_hash, User.is_active, User.is_admin,
               User.organisation_id).order_by(User.email)
    ).all()  # fmt: skip
    return users, db.scalar(select(func.count()).select_from(AuditLog))


def actions(db):
    rows = db.execute(
        select(AuditLog.action, AuditLog.user_id, AuditLog.entity_type, AuditLog.entity_id)
        .order_by(AuditLog.id)
    ).all()  # fmt: skip
    return [tuple(row) for row in rows]


def test_an_admin_sees_only_their_own_organisation(admin):
    response = admin.get(USERS)
    assert response.status_code == 200
    assert [user["email"] for user in response.json()] == [ADMIN, CLERK]
    assert "argon2" not in response.text


def test_an_admin_creates_a_user_in_their_own_organisation(admin, client, db, people):
    response = admin.post(USERS, json=NEW | {"email": "New@Manufacturer.medishield.example"})
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == NEW["email"]
    assert body["organisationId"] == str(people["admin"].organisation_id)
    assert (body["isAdmin"], body["isActive"]) == (False, True)
    assert NEW["password"] not in response.text and "argon2" not in response.text
    stored = db.get(User, uuid.UUID(body["id"]))
    assert stored.password_hash.startswith("$argon2id$")
    assert actions(db) == [("user.create", people["admin"].id, "user", body["id"])]
    assert log_in(client, NEW["email"], NEW["password"]).status_code == 200


@pytest.mark.parametrize(
    "change",
    [
        {"organisationId": "PHARMACY"},
        {"organisation_id": "PHARMACY"},
        {"role": "REGULATOR"},
        {"password": "eleven-char"},
        {"password": "x" * 129},
        {"email": "no-at-sign"},
        {"email": "two@@medishield.example"},
        {"email": "a b@medishield.example"},
        {"isAdmin": "yes"},
    ],
)
def test_a_user_is_not_created_from_a_body_that_is_not_valid(admin, db, people, change):
    if "organisationId" in change or "organisation_id" in change:
        change = dict.fromkeys(change, str(people["outsider"].organisation_id))
    before = snapshot(db)
    response = admin.post(USERS, json=NEW | change)
    assert (response.status_code, response.json()["code"]) == (400, "INVALID_INPUT")
    assert snapshot(db) == before


@pytest.mark.parametrize("length", [12, 128])
def test_passwords_at_the_limits_are_accepted(admin, length):
    assert admin.post(USERS, json=NEW | {"password": "x" * length}).status_code == 201


@pytest.mark.parametrize("email", [CLERK.upper(), OUTSIDER])
def test_a_taken_email_gives_409_and_changes_nothing(admin, db, email):
    before = snapshot(db)
    response = admin.post(USERS, json=NEW | {"email": email})
    assert (response.status_code, response.json()["code"]) == (409, "CONFLICT")
    assert snapshot(db) == before


def test_a_non_admin_gets_403(client, db, people):
    log_in(client, CLERK)
    before = snapshot(db)
    answers = [
        client.get(USERS),
        client.post(USERS, json=NEW | {"isAdmin": True}),
        client.patch(f"{USERS}/{people['clerk'].id}", json={"isAdmin": True}),
    ]
    assert [a.status_code for a in answers] == [403, 403, 403]
    assert snapshot(db) == before


def test_a_demoted_admin_loses_their_rights_at_once(admin, db, people):
    people["admin"].is_admin = False
    db.commit()
    assert admin.get(USERS).status_code == 403


def test_without_a_session_gives_401(client, people):
    assert client.get(USERS).status_code == 401
    assert client.post(USERS, json=NEW).status_code == 401


@pytest.mark.parametrize("who", ["outsider", "nobody"])
def test_another_organisations_user_gives_404(admin, db, people, who):
    user_id = people[who].id if who in people else uuid.uuid4()
    before = snapshot(db)
    change = {"isActive": False, "password": "another-password-1"}
    response = admin.patch(f"{USERS}/{user_id}", json=change)
    assert (response.status_code, response.json()["code"]) == (404, "NOT_FOUND")
    assert snapshot(db) == before


@pytest.mark.parametrize("change", [{"isActive": False}, {"isAdmin": False}])
def test_an_admin_cannot_deactivate_or_demote_themselves(admin, db, people, change):
    before = snapshot(db)
    response = admin.patch(
        f"{USERS}/{people['admin'].id}", json=change | {"password": "another-password-1"}
    )
    assert (response.status_code, response.json()["code"]) == (403, "OWN_ACCOUNT")
    assert snapshot(db) == before


def test_deactivating_ends_the_users_session_and_login(admin, app, db, people):
    clerk = browser(app)
    log_in(clerk, CLERK)
    response = admin.patch(f"{USERS}/{people['clerk'].id}", json={"isActive": False})
    assert response.status_code == 200 and response.json()["isActive"] is False
    assert clerk.get("/api/v1/auth/me").status_code == 401
    assert log_in(clerk, CLERK).status_code == 401


def test_a_new_password_ends_the_users_session(admin, app, people):
    clerk = browser(app)
    log_in(clerk, CLERK)
    change = {"password": "another-password-1"}
    assert admin.patch(f"{USERS}/{people['clerk'].id}", json=change).status_code == 200
    assert clerk.get("/api/v1/auth/me").status_code == 401
    assert log_in(clerk, CLERK, PASSWORD).status_code == 401
    assert log_in(clerk, CLERK, change["password"]).status_code == 200


def test_each_change_writes_an_audit_entry_without_the_password(admin, db, people):
    clerk = people["clerk"]
    url = f"{USERS}/{clerk.id}"
    for change in [
        {"password": "another-password-1"},
        {"isAdmin": True},
        {"isActive": False},
        {"isActive": True, "isAdmin": False},
        {"isActive": True},  # already so: nothing to record
        {},
    ]:
        assert admin.patch(url, json=change).status_code == 200
    by = people["admin"].id
    assert actions(db) == [
        (action, by, "user", str(clerk.id))
        for action in [
            "user.set_password",
            "user.grant_admin",
            "user.deactivate",
            "user.activate",
            "user.revoke_admin",
        ]
    ]


@pytest.mark.parametrize(
    "change",
    [
        {"password": "eleven-char"},
        {"password": None},
        {"isActive": None},
        {"isAdmin": "no"},
        {"email": "other@medishield.example"},
        {"organisationId": str(uuid.uuid4())},
    ],
)
def test_a_patch_that_is_not_valid_changes_nothing(admin, db, people, change):
    before = snapshot(db)
    assert admin.patch(f"{USERS}/{people['clerk'].id}", json=change).status_code == 400
    assert snapshot(db) == before


# --- the seed command ---

SEEDED = [
    f"admin@{name}.medishield.example"
    for name in ["regulator", "manufacturer", "distributor", "pharmacy"]
]


@pytest.fixture
def run_seed(db, monkeypatch, capsys):
    """Runs the command itself on the test's session, so that each of its commits counts."""
    monkeypatch.setattr(seed, "Session", lambda engine: nullcontext(db))

    def run() -> str:
        seed.main()
        return capsys.readouterr().out

    return run


def rows(db):
    organisations = db.execute(
        select(Organisation.name, Organisation.msp_id, Role.name)
        .join(Role, Role.id == Organisation.role_id)
        .order_by(Role.id)
    ).all()
    users = db.execute(select(User.email, User.is_admin, User.password_hash)).all()
    return [tuple(row) for row in organisations], sorted(tuple(row) for row in users)


def test_the_seed_creates_four_organisations_with_one_admin_each(run_seed, db, client, caplog):
    printed = run_seed()
    organisations, users = rows(db)
    assert organisations == [
        ("regulator", "RegulatorMSP", "REGULATOR"),
        ("manufacturer", "ManufacturerMSP", "MANUFACTURER"),
        ("distributor", "DistributorMSP", "DISTRIBUTOR"),
        ("pharmacy", "PharmacyMSP", "PHARMACY"),
    ]
    assert [user[:2] for user in users] == sorted((email, True) for email in SEEDED)
    passwords = dict(re.findall(r"(admin@\S+)\s+(\S+)", printed))
    assert set(passwords) == set(SEEDED) and len(set(passwords.values())) == 4
    for email, password in passwords.items():
        assert printed.count(password) == 1 and password not in caplog.text
        assert len(password) >= 12
        assert log_in(client, email, password).status_code == 200
    seeded = db.scalars(select(AuditLog).where(AuditLog.user_id.is_(None))).all()
    assert len(seeded) == 8  # four organisations and four users
    contacts = db.scalars(select(Organisation.address)).all()
    assert all("demonstration" in address.lower() for address in contacts)


def test_the_seed_matches_the_networks_names():
    orgs = (Path(__file__).parents[2] / "network" / "orgs.sh").read_text()
    names = re.search(r"^ORGS=\((.*)\)$", orgs, re.MULTILINE).group(1).split()
    assert [name for name, _, _ in seed.ORGANISATIONS] == names
    assert [msp for _, msp, _ in seed.ORGANISATIONS] == [n.title() + "MSP" for n in names]


def test_a_second_seed_changes_nothing(run_seed, db):
    run_seed()
    before = rows(db), actions(db)
    printed = run_seed()
    assert (rows(db), actions(db)) == before
    assert "@" not in printed


def test_a_seed_that_fails_creates_nothing_and_prints_no_password(run_seed, db, capsys):
    # The last admin's email is already taken, so the last insert fails.
    make_user(db, SEEDED[-1], "OtherMSP")
    before = rows(db), actions(db)
    with pytest.raises(IntegrityError):
        run_seed()
    db.rollback()
    assert (rows(db), actions(db)) == before
    assert capsys.readouterr().out == ""
