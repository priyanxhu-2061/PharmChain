"""Settings, read from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    # The URL holds the database password. SecretStr keeps it out of printed objects.
    database_url: SecretStr
    # Signs user tokens. Only the running API needs it: migrations and the seed do not.
    token_private_key_path: Path | None = None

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


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        # Pydantic's own message shows the values, so only the names are passed on.
        names = ", ".join(str(item["loc"][0]).upper() for item in error.errors())
        if "DATABASE_URL" in names:
            names += " (it must start with postgresql+psycopg://)"
        raise SystemExit(f"missing or invalid settings: {names}") from None
