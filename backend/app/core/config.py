"""Settings, read from environment variables."""

from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    # A URL may hold the password, so SecretStr keeps it out of printed objects.
    database_url: SecretStr
    # A file with the password. compose.yaml gives it this way, so that "docker inspect", which
    # shows the environment, does not show it.
    database_password_file: Path | None = None
    # For app/migrate.py only: the password it gives the role that the API connects as.
    app_database_password_file: Path | None = None
    # Signs user tokens. Only the running API needs it: migrations and the seed do not.
    token_private_key_path: Path | None = None
    # Turns scratch codes into verifiers (core/codes.py). Only the running API needs it.
    pepper_path: Path | None = None
    # The page that a label's QR code opens. The label's data follows it as the fragment, which
    # a browser does not send to the server.
    verify_url: str = "https://localhost:5173/verify"

    @field_validator("database_url")
    @classmethod
    def must_be_a_postgresql_url(cls, value: SecretStr) -> SecretStr:
        try:
            driver = make_url(value.get_secret_value()).drivername
        except (ArgumentError, ValueError):
            driver = None
        if driver != "postgresql+psycopg":
            raise ValueError("not a postgresql+psycopg URL")
        return value

    @field_validator("verify_url")
    @classmethod
    def must_be_a_plain_https_address(cls, value: str) -> str:
        parts = urlsplit(value)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.port == 0  # and a port that is not a number raises here
            # "?" or "#" with nothing after it would spoil the address too.
            or any(character in value for character in "?#@")
            or any(character.isspace() for character in value)
        ):
            raise ValueError("not a plain https address")
        return value

    def url(self) -> URL:
        """The database URL with the password of the file, if there is one."""
        url = make_url(self.database_url.get_secret_value())
        if self.database_password_file is None:
            return url
        return url.set(
            password=read_password(self.database_password_file, "DATABASE_PASSWORD_FILE")
        )


def read_password(path: Path | None, setting: str) -> str:
    try:
        password = path.read_text().strip() if path else ""
    except (OSError, UnicodeDecodeError):
        password = ""
    if not password:
        raise SystemExit(f"missing or invalid settings: {setting}")
    return password


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        # Pydantic's own message shows the values, so only the names are passed on.
        names = ", ".join(str(item["loc"][0]).upper() for item in error.errors())
        if "DATABASE_URL" in names:
            names += " (it must start with postgresql+psycopg://)"
        if "VERIFY_URL" in names:
            names += " (an https:// address without a query or fragment)"
        raise SystemExit(f"missing or invalid settings: {names}") from None
