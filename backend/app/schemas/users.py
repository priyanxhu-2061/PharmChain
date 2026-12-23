"""What an admin may send to create or change a user."""

from typing import Annotated

from pydantic import StrictBool, StringConstraints, model_validator

from app.schemas.auth import Email, Input, Password

# A password that is set, unlike one that is only checked at login, has a minimum length.
NewPassword = Annotated[Password, StringConstraints(min_length=12)]


class UserCreate(Input):
    # No organisation: a new user always joins the admin's own.
    email: Email
    password: NewPassword
    is_admin: StrictBool = False


class UserChange(Input):
    """Only the fields that are sent change."""

    password: NewPassword | None = None
    is_active: StrictBool | None = None
    is_admin: StrictBool | None = None

    @model_validator(mode="after")
    def no_nulls(self):
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("a field that is sent needs a value")
        return self
