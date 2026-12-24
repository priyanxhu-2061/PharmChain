"""Medicines and batches."""

import uuid

from sqlalchemy import String, and_, cast, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.hashing import batch_hash
from app.models import AuditLog, BlockchainTransaction, Medicine, MedicineBatch, Organisation
from app.schemas.catalogue import BatchCreate, BatchOut, MedicineCreate, MedicineOut
from app.services import ledger
from app.services.effects import REGISTER_BATCH
from app.services.gateway import GatewayClient
from app.services.recalls import BATCH_RECALL_STATUS
from app.services.users import CurrentUser


def shown_medicine(medicine: Medicine, manufacturer_msp: str) -> MedicineOut:
    return MedicineOut(
        id=medicine.id,
        manufacturer_msp=manufacturer_msp,
        code=medicine.code,
        brand_name=medicine.brand_name,
        generic_name=medicine.generic_name,
        strength=medicine.strength,
        dosage_form=medicine.dosage_form,
    )


def list_medicines(session: Session, limit: int, offset: int) -> list[MedicineOut]:
    rows = session.execute(
        select(Medicine, Organisation.msp_id)
        .join(Organisation, Organisation.id == Medicine.manufacturer_id)
        .order_by(Medicine.code, Medicine.id)
        .limit(limit)
        .offset(offset)
    )
    return [shown_medicine(medicine, msp_id) for medicine, msp_id in rows]


def create_medicine(session: Session, actor: CurrentUser, new: MedicineCreate) -> MedicineOut:
    medicine = Medicine(manufacturer_id=actor.organisation_id, **new.model_dump())
    session.add(medicine)
    session.flush()  # a taken code is refused here, and the ID is filled in
    session.add(
        AuditLog(
            user_id=actor.id,
            action="medicine.create",
            entity_type="medicine",
            entity_id=str(medicine.id),
        )
    )
    result = shown_medicine(medicine, actor.msp_id)
    session.commit()
    return result


def shown_batch(
    batch: MedicineBatch,
    medicine: Medicine,
    manufacturer_msp: str,
    status: str,
    tx_id: str | None,
    recall_status: str = "NONE",
) -> BatchOut:
    return BatchOut(
        id=batch.id,
        medicine_id=batch.medicine_id,
        manufacturer_msp=manufacturer_msp,
        medicine_code=medicine.code,
        brand_name=medicine.brand_name,
        batch_no=batch.batch_no,
        manufacture_date=batch.manufacture_date,
        expiry_date=batch.expiry_date,
        data_hash=batch.data_hash,
        status=status,
        tx_id=tx_id,
        recall_status=recall_status,
        pending=batch.pending_tx_id is not None,
    )


def readable_batches(actor: CurrentUser):
    """The batches that exist for this user, with what is shown of each. The regulator reads
    every batch, anyone else only those of their own organisation."""
    query = (
        select(
            MedicineBatch,
            Medicine,
            Organisation.msp_id,
            BlockchainTransaction.status,
            BlockchainTransaction.tx_id,
            BATCH_RECALL_STATUS,
        )
        .join(Medicine, Medicine.id == MedicineBatch.medicine_id)
        .join(Organisation, Organisation.id == Medicine.manufacturer_id)
        .join(
            BlockchainTransaction,
            and_(
                BlockchainTransaction.entity_type == ledger.BATCH,
                BlockchainTransaction.entity_id == cast(MedicineBatch.id, String),
                BlockchainTransaction.function_name == REGISTER_BATCH,
            ),
        )
    )
    if actor.role == "REGULATOR":
        return query
    return query.where(Medicine.manufacturer_id == actor.organisation_id)


def list_batches(
    session: Session, actor: CurrentUser, batch_no: str | None, limit: int, offset: int
) -> list[BatchOut]:
    query = readable_batches(actor)
    if batch_no is not None:
        # autoescape: "%" and "_" in the text stand for themselves.
        query = query.where(MedicineBatch.batch_no.icontains(batch_no, autoescape=True))
    rows = session.execute(
        query.order_by(MedicineBatch.batch_no, MedicineBatch.id).limit(limit).offset(offset)
    )
    return [shown_batch(*row) for row in rows]


def get_batch(session: Session, actor: CurrentUser, batch_id: uuid.UUID) -> BatchOut:
    row = session.execute(readable_batches(actor).where(MedicineBatch.id == batch_id)).one_or_none()
    # The same answer for no such batch and for one that this user may not see.
    if row is None:
        raise ApiError(404, "NOT_FOUND", "no such batch")
    return shown_batch(*row)


def create_batch(
    session: Session, gateway: GatewayClient, actor: CurrentUser, key: uuid.UUID, new: BatchCreate
) -> BatchOut:
    batch_id = uuid.uuid4()
    saved: list[BatchOut] = []

    def prepare(row_id: uuid.UUID) -> dict:
        medicine = session.get(Medicine, new.medicine_id)
        if medicine is None or medicine.manufacturer_id != actor.organisation_id:
            raise ApiError(404, "NOT_FOUND", "no such medicine")
        # The ID first: it is part of the hash.
        batch = MedicineBatch(id=batch_id, pending_tx_id=row_id, **new.model_dump())
        batch.data_hash = batch_hash(batch, medicine, actor.msp_id)
        session.add(batch)
        session.flush()  # a taken batch number is refused here
        saved.append(shown_batch(batch, medicine, actor.msp_id, "PENDING", None))
        return {
            "batchId": str(batch_id),
            "dataHash": batch.data_hash,
            "expiryDate": batch.expiry_date.isoformat(),
        }

    outcome = ledger.submit(
        session,
        gateway,
        actor,
        key=key,
        operation=REGISTER_BATCH,
        request=new.model_dump(mode="json"),
        entity_type=ledger.BATCH,
        entity_id=str(batch_id),
        action="batch.register",
        prepare=prepare,
    )
    # The answer is made from what was saved, not read again: after a commit on Fabric, a
    # database that has stopped answering must not turn the answer into an error.
    if not outcome.replayed:
        settled = {"status": outcome.status, "tx_id": outcome.tx_id}
        # A settled registration holds the batch no longer.
        return saved[0].model_copy(update=settled | {"pending": outcome.status == "PENDING"})
    # A repeated request.
    try:
        return get_batch(session, actor, uuid.UUID(outcome.entity_id))
    except ApiError:
        # The reconcile command may have removed the batch since the row was read.
        ledger.raise_if_failed(ledger.by_key(session, ledger.stored_key(actor, key)))
        raise
