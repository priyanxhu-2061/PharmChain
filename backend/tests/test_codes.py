"""Unit IDs, scratch codes, their verifiers, and the pepper."""

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core import codes
from app.core.config import get_settings
from app.core.db import get_engine
from app.core.errors import ApiError
from app.main import create_app
from app.models import PepperVersion
from app.services import units

UNIT = "MFRGGZDFMZTWQ2LKNNWG23TPOA"
FAKE_PEPPER = b"an-obviously-fake-pepper-for-tests"
VECTOR = "1a148af9708018c3674a22076168ad5b886af3fa52a88891e92134f13f602eb5"
ANOTHER = b"another-obviously-fake-pepper-for-tests"


def test_a_unit_code_is_128_random_bits_in_base32():
    made = {codes.new_unit_code() for _ in range(1000)}
    assert len(made) == 1000
    assert {len(each) for each in made} == {26}
    assert set("".join(made)) == set("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567")


def test_a_scratch_code_has_no_letter_that_looks_like_another():
    made = {codes.new_scratch_code() for _ in range(1000)}
    assert len(made) == 1000
    assert {(len(each), each[5]) for each in made} == {(11, "-")}
    assert set("".join(made)) == set("23456789ABCDEFGHJKLMNPQRSTUVWXYZ-")


@pytest.mark.parametrize("typed", ["abcde-23456", "ABCDE 23456", " AbCdE2 3456", "ABCDE23456"])
def test_a_code_is_the_same_however_it_is_typed(typed):
    assert codes.normalise(typed) == "ABCDE23456"
    assert codes.verifier(FAKE_PEPPER, UNIT, typed) == codes.verifier(
        FAKE_PEPPER, UNIT, "ABCDE23456"
    )


def test_the_verifier_matches_a_fixed_vector():
    # Made with: printf '<unit>:ABCDE23456' | openssl dgst -sha256 -hmac '<pepper>'
    assert codes.verifier(FAKE_PEPPER, UNIT, "abcde-23456").hex() == VECTOR


def test_the_verifier_depends_on_every_part():
    different = {
        codes.verifier(FAKE_PEPPER, UNIT, "ABCDE23456"),
        codes.verifier(FAKE_PEPPER, UNIT[::-1], "ABCDE23456"),
        codes.verifier(FAKE_PEPPER, UNIT, "ABCDE23457"),
        codes.verifier(ANOTHER, UNIT, "ABCDE23456"),
        codes.check_value(FAKE_PEPPER),
        codes.check_value(ANOTHER),
    }
    assert len(different) == 6


# --- The pepper ---


@pytest.fixture
def use_pepper(engine, monkeypatch, tmp_path):
    """use_pepper(content) puts that in the pepper file; None leaves the file missing."""

    def use(content: bytes | None) -> None:
        path = tmp_path / "pepper"
        if content is not None:
            path.write_bytes(content)
        monkeypatch.setenv("PEPPER_PATH", str(path))
        get_settings.cache_clear()
        codes.pepper.cache_clear()

    yield use
    monkeypatch.undo()
    get_settings.cache_clear()
    codes.pepper.cache_clear()


@pytest.fixture
def no_check_value(engine):
    """No stored check value before the test, nor after it, so that no other test finds its own."""

    def forget():
        with engine.begin() as connection:
            connection.execute(delete(PepperVersion))

    forget()
    yield
    forget()


def stops_with() -> str:
    with pytest.raises(SystemExit) as stop:
        create_app()
    assert stop.value.__suppress_context__ or stop.value.__context__ is None
    return str(stop.value)


@pytest.mark.parametrize("content", [None, b"", b"x" * 31, b" " * 40, b"x" * 31 + b"\n\n"])
def test_a_missing_or_short_pepper_stops_the_api(use_pepper, content):
    use_pepper(content)
    said = stops_with()
    assert said.startswith("missing or invalid settings: PEPPER_PATH")
    assert "xxx" not in said


def test_a_pepper_that_is_not_set_stops_the_api(use_pepper, monkeypatch):
    use_pepper(None)
    monkeypatch.delenv("PEPPER_PATH")
    assert stops_with().startswith("missing or invalid settings: PEPPER_PATH")


def test_white_space_around_the_pepper_does_not_count(use_pepper):
    use_pepper(b"\n " + FAKE_PEPPER + b" \n")
    assert codes.pepper() == FAKE_PEPPER


def test_another_pepper_than_the_stored_one_stops_the_api(use_pepper, no_check_value):
    use_pepper(FAKE_PEPPER)
    create_app()
    create_app()  # the same one again is fine
    use_pepper(ANOTHER)
    said = stops_with()
    assert said.startswith("missing or invalid settings: PEPPER_PATH")
    assert ANOTHER.decode() not in said and codes.check_value(ANOTHER).hex() not in said
    with Session(get_engine()) as session:
        (row,) = session.scalars(select(PepperVersion)).all()
        # Kept, and it is not the pepper.
        assert (row.version, row.check_value) == (1, codes.check_value(FAKE_PEPPER))
        assert FAKE_PEPPER not in row.check_value


def test_a_database_that_is_down_does_not_stop_the_api(use_pepper, monkeypatch, caplog):
    use_pepper(FAKE_PEPPER)  # not the stored one, which cannot be read now
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u@127.0.0.1:1/none")
    get_settings.cache_clear()
    get_engine.cache_clear()
    try:
        create_app()
    finally:
        get_engine.cache_clear()
    assert "pepper is not checked" in caplog.text


def test_two_first_starts_at_once_agree_on_one_pepper(no_check_value, monkeypatch):
    mine, start = threading.local(), threading.Barrier(2, timeout=10)
    monkeypatch.setattr(codes, "pepper", lambda: mine.pepper)

    def first_start(pepper: bytes) -> str:
        mine.pepper = pepper
        with Session(get_engine()) as session:
            session.scalar(select(func.now()))  # connected before the race
            start.wait()
            try:
                units.checked_pepper(session)
            except ApiError as error:
                return error.code
        return "ok"

    for peppers, said in [
        ((FAKE_PEPPER, FAKE_PEPPER), ["ok", "ok"]),
        ((FAKE_PEPPER, ANOTHER), ["WRONG_PEPPER", "ok"]),
    ]:
        for _ in range(10):
            with Session(get_engine()) as session:
                session.execute(delete(PepperVersion))
                session.commit()
            with ThreadPoolExecutor(2) as pool:
                assert sorted(pool.map(first_start, peppers)) == said


# --- The address in a label ---


@pytest.mark.parametrize(
    "url",
    [
        "",
        "http://medishield.example/verify",
        "https://",
        "https://medishield.example/verify#",
        "https://medishield.example/verify#part",
        "https://medishield.example/verify?",
        "https://medishield.example/verify?a=b",
        "https://medishield.example/ver ify",
        "https://medishield.example/verify\n",
        "https://user:word@medishield.example/verify",
        "https://medishield.example:port/verify",
    ],
)
def test_a_wrong_verify_url_stops_the_api(use_pepper, monkeypatch, url):
    monkeypatch.setenv("VERIFY_URL", url)
    get_settings.cache_clear()
    said = stops_with()
    assert said.startswith("missing or invalid settings: VERIFY_URL")
    assert "medishield.example" not in said


def test_the_verify_url_has_a_default(monkeypatch, use_pepper):
    monkeypatch.delenv("VERIFY_URL", raising=False)
    get_settings.cache_clear()
    assert get_settings().verify_url == "https://localhost:5173/verify"
