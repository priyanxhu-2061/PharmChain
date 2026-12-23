"""Settings, read from environment variables."""

from functools import lru_cache

from pydantic import SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    # The URL holds the database password. SecretStr keeps it out of printed objects.
    database_url: SecretStr

    @field_validator("database_url")
    @classmethod
    def must_be_a_url(cls, value: SecretStr) -> SecretStr:
        try:
            make_url(value.get_secret_value())
        except (ArgumentError, ValueError):
            raise ValueError("not a database URL") from None
        return value


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        # Pydantic's own message shows the values, so only the names are passed on.
        names = ", ".join(str(item["loc"][0]).upper() for item in error.errors())
        raise SystemExit(f"missing or invalid settings: {names}") from None
