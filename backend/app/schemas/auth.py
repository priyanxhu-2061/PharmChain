"""What login takes, and what is shown of the signed-in user."""

import uuid
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints
from pydantic.alias_generators import to_camel


class Input(BaseModel):
    """A request body: camelCase names, and nothing that is not listed."""

    model_config = ConfigDict(extra="forbid", alias_generator=to_camel)


class Output(BaseModel):
    """A response: written in camelCase, built in our code with the Python names."""

    model_config = ConfigDict(alias_generator=to_camel, validate_by_name=True)


# Our own pattern: the usual email checkers refuse the reserved domain medishield.example.
# Printable ASCII only, so that Python and PostgreSQL agree on what lower case is.
Email = Annotated[
    str, StringConstraints(max_length=254, pattern=r"^[!-?A-~]+@[!-?A-~]+\.[!-?A-~]+$")
]


def must_be_text(value: str) -> str:
    value.encode()  # JSON can carry half a character pair, which cannot be hashed
    return value


# The upper limit keeps a huge value from tying up Argon2.
Password = Annotated[
    str, StringConstraints(min_length=1, max_length=128), AfterValidator(must_be_text)
]


class LoginRequest(Input):
    email: Email
    password: Password


class UserOut(Output):
    id: uuid.UUID
    email: str
    organisation_id: uuid.UUID
    msp_id: str
    role: str
    is_admin: bool
    is_active: bool


class SessionOut(Output):
    user: UserOut
    csrf_token: str
