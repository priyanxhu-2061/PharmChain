"""Organisations. Their status is asked of the ledger and never stored."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import security
from app.core.errors import ApiError
from app.models import Organisation, Role
from app.schemas.organisations import OrganisationOut, StatusChangeOut
from app.services import ledger
from app.services.gateway import GatewayClient, LedgerRefused, LedgerUnavailable
from app.services.users import CurrentUser

OPERATIONS = {"approve": "ApproveOrganisation", "suspend": "SuspendOrganisation"}


def list_organisations(
    session: Session, gateway: GatewayClient, actor: CurrentUser, limit: int, offset: int
) -> list[OrganisationOut]:
    rows = session.execute(
        select(Organisation.id, Organisation.name, Organisation.msp_id, Role.name.label("role"))
        .join(Role, Role.id == Organisation.role_id)
        .order_by(Organisation.name, Organisation.id)
        .limit(limit)
        .offset(offset)
    ).all()
    session.rollback()  # no transaction while the gateway is asked

    result, reachable = [], True
    for row in rows:
        status = None
        if reachable:
            try:
                token = security.create_gateway_token(str(actor.id), actor.msp_id, actor.role)
                answer = gateway.call(actor.msp_id, token, "GetOrganisation", {"mspId": row.msp_id})
                status = answer.result["status"]
            except LedgerUnavailable:
                # The names can still be read. Asking again would only wait again.
                reachable = False
            except LedgerRefused as refused:
                if refused.code != "NOT_FOUND":
                    raise ledger.failure(refused.code, refused.message) from None
        result.append(
            OrganisationOut(
                id=row.id, name=row.name, msp_id=row.msp_id, role=row.role, ledger_status=status
            )
        )
    return result


def change_status(
    session: Session,
    gateway: GatewayClient,
    actor: CurrentUser,
    key: uuid.UUID,
    organisation_id: uuid.UUID,
    action: str,
) -> StatusChangeOut:
    msp_id = session.scalar(select(Organisation.msp_id).where(Organisation.id == organisation_id))
    if msp_id is None:
        raise ApiError(404, "NOT_FOUND", "no such organisation")
    outcome = ledger.submit(
        session,
        gateway,
        actor,
        key=key,
        operation=OPERATIONS[action],
        request={"organisationId": str(organisation_id)},
        entity_type=ledger.ORGANISATION,
        entity_id=str(organisation_id),
        action=f"organisation.{action}",
        # No business row: the status lives only on the ledger.
        prepare=lambda row_id: {"mspId": msp_id},
    )
    return StatusChangeOut(
        organisation_id=organisation_id, status=outcome.status, tx_id=outcome.tx_id
    )
