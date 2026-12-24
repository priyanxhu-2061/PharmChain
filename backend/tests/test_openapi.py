"""The description of the API that the pages are built from."""

import subprocess
import sys

from conftest import BACKEND

STORED = BACKEND.parent / "frontend" / "openapi.json"


def described() -> str:
    """What the command prints where there is no database and no secret: an empty environment."""
    command = [sys.executable, "-m", "app.openapi"]
    return subprocess.run(
        command, cwd=BACKEND, env={}, capture_output=True, text=True, check=True
    ).stdout


def test_the_stored_description_is_what_the_api_says_now():
    # If this fails: cd backend && uv run python -m app.openapi > ../frontend/openapi.json
    assert STORED.read_text() == described()
