"""Organisations and their users. An organisation's approval status is only on the ledger."""

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, SmallInteger, String, Text, false, true
from sqlalchemy.orm import Mapped, mapped_column, validates

from app.models.base import Base, CreatedAt, UuidKey


class Role(Base):
    __tablename__ = "roles"

    # The migration inserts the four rows with fixed IDs.
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(32), unique=True)


class Organisation(UuidKey, CreatedAt, Base):
    __tablename__ = "organisations"

    name: Mapped[str] = mapped_column(String(200))
    role_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("roles.id"), index=True)
    msp_id: Mapped[str] = mapped_column(String(64), unique=True)
    licence_no: Mapped[str] = mapped_column(String(64), unique=True)
    address: Mapped[str] = mapped_column(Text)
    contact_email: Mapped[str] = mapped_column(String(254))


class User(UuidKey, CreatedAt, Base):
    __tablename__ = "users"
    # With the unique constraint, this makes an email unique whatever its letter case.
    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lower_case"),)

    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id"), index=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(server_default=true())
    # Only an organisation's admin manages its users.
    is_admin: Mapped[bool] = mapped_column(server_default=false())

    @validates("email")
    def lower_case_email(self, key: str, email: str) -> str:
        return email.lower()
