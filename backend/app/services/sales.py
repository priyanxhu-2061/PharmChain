"""Sales: a pharmacy records that it has sold a pack. The contract decides whether it may."""

import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Medicine, MedicineBatch, MedicineUnit, Sale
from app.schemas.sales import SaleChangeOut, SaleCreate, SaleOut
from app.services import ledger
from app.services.effects import RECORD_SALE
from app.services.gateway import GatewayClient
from app.services.units import take_own
from app.services.users import CurrentUser


def record_sale(
    session: Session, gateway: GatewayClient, actor: CurrentUser, key: uuid.UUID, new: SaleCreate
) -> SaleChangeOut:
    def prepare(row_id: uuid.UUID) -> dict:
        (unit,) = take_own(session, actor, [new.unit_code], row_id)
        # A pack that has a sale keeps that row as it is. This request still goes to the
        # contract, which answers ALREADY_SOLD, and its failure finds no row of its own.
        session.execute(
            insert(Sale)
            .values(id=row_id, unit_id=unit.id, pharmacy_id=actor.organisation_id, sold_by=actor.id)
            .on_conflict_do_nothing(index_elements=["unit_id"])
        )
        return {"unitId": unit.unit_code}

    outcome = ledger.submit(
        session,
        gateway,
        actor,
        key=key,
        operation=RECORD_SALE,
        request=new.model_dump(mode="json"),
        entity_type=ledger.UNIT,
        entity_id=new.unit_code,
        action="sale.record",
        prepare=prepare,
    )
    # Nothing is read: after a commit on Fabric, a database that has stopped answering must not
    # turn the answer into an error.
    return SaleChangeOut(
        unit_code=outcome.entity_id, pending=outcome.status == "PENDING", tx_id=outcome.tx_id
    )


def list_sales(session: Session, actor: CurrentUser, limit: int, offset: int) -> list[SaleOut]:
    rows = session.execute(
        select(
            MedicineUnit.unit_code,
            Medicine.code.label("medicine_code"),
            Medicine.brand_name,
            MedicineBatch.batch_no,
            Sale.sold_at,
            # Only the write that made this row: a refused second sale may be holding the pack.
            MedicineUnit.pending_tx_id.is_not_distinct_from(Sale.id).label("pending"),
        )
        .join(MedicineUnit, MedicineUnit.id == Sale.unit_id)
        .join(MedicineBatch, MedicineBatch.id == MedicineUnit.batch_id)
        .join(Medicine, Medicine.id == MedicineBatch.medicine_id)
        .where(Sale.pharmacy_id == actor.organisation_id)
        .order_by(Sale.sold_at.desc(), Sale.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [SaleOut(**row._mapping) for row in rows]
