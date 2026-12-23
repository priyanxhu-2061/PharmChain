"""Creates the four organisations and one admin for each: python -m app.seed

The passwords are printed once and kept nowhere. What exists already is left alone.
"""

import secrets

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import security
from app.core.db import get_engine
from app.models import AuditLog, Organisation, Role, User

# Names, MSP IDs and domains are those of network/orgs.sh.
ORGANISATIONS = [
    ("regulator", "RegulatorMSP", "REGULATOR"),
    ("manufacturer", "ManufacturerMSP", "MANUFACTURER"),
    ("distributor", "DistributorMSP", "DISTRIBUTOR"),
    ("pharmacy", "PharmacyMSP", "PHARMACY"),
]


def audit(session: Session, entity_type: str, entity_id: object) -> None:
    # No user: the command line did this.
    session.add(AuditLog(action="seed", entity_type=entity_type, entity_id=str(entity_id)))


def seed(session: Session) -> list[tuple[str, str]]:
    """Returns each new email with its password, after one commit: all of them or none."""
    created = []
    for name, msp_id, role in ORGANISATIONS:
        if session.scalar(select(Organisation.id).where(Organisation.msp_id == msp_id)):
            continue
        domain = f"{name}.medishield.example"
        organisation = Organisation(
            name=name,
            role_id=session.scalar(select(Role.id).where(Role.name == role)),
            msp_id=msp_id,
            licence_no=f"DEMO-LICENCE-{name.upper()}",
            address="Demonstration data, not a real address",
            contact_email=f"demo-contact@{domain}",
        )
        session.add(organisation)
        session.flush()  # the models have no relationship(), so the parent goes first
        password = secrets.token_urlsafe(18)
        user = User(
            organisation_id=organisation.id,
            email=f"admin@{domain}",
            password_hash=security.hash_password(password),
            is_admin=True,
        )
        session.add(user)
        session.flush()
        audit(session, "organisation", organisation.id)
        audit(session, "user", user.id)
        created.append((user.email, password))
    session.commit()
    return created


def main() -> None:
    try:
        with Session(get_engine()) as session:
            created = seed(session)
    except IntegrityError as error:
        # The name only: PostgreSQL's message quotes the row.
        name = error.orig.diag.constraint_name
        raise SystemExit(f"nothing was created, refused by constraint {name}") from None
    if not created:
        print("The four organisations exist already. Nothing was changed.")
        return
    # print, not logging: the passwords must not end up in a log.
    print("Write these passwords down now. They are not shown again.")
    for email, password in created:
        print(f"{email}  {password}")


if __name__ == "__main__":
    main()
