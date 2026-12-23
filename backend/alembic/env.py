"""Tells Alembic where the database is and what the tables should look like."""

from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import get_settings
from app.models import Base


def run_migrations() -> None:
    url = get_settings().database_url.get_secret_value()
    engine = create_engine(url, poolclass=pool.NullPool, hide_parameters=True)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()


# Writing SQL without a database ("--sql") is not used here.
run_migrations()
