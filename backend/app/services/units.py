"""Medicine units: registering them, the labels that are returned once, stock and history."""

import hmac
import logging
import uuid
from dataclasses import dataclass

from sqlalchemy import Row, Uuid, cast, exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import codes, security
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.hashing import batch_hash, unit_hash
from app.models import (
    BlockchainTransaction,
    Medicine,
    MedicineBatch,
    MedicineUnit,
    Organisation,
    PepperVersion,
    ScratchVerifier,
    Shipment,
    UnitGroup,
)
from app.schemas.units import HistoryEntryOut, HistoryOut, LabelOut, UnitGroupOut, UnitOut
from app.services import ledger
from app.services.catalogue import readable_batches
from app.services.effects import ACCEPT, REGISTER_UNITS
from app.services.gateway import GatewayClient, LedgerRefused, LedgerUnavailable
from app.services.recalls import in_force
from app.services.users import CurrentUser

log = logging.getLogger(__name__)

PROVISIONAL = (
    "the ledger has not confirmed these units yet: keep the labels, and use them only once a "
    "repeat of this Idempotency-Key reports COMMITTED"
)
SHOWN_ONCE = (
    "labels are shown only once; the units stay registered; make new units if the labels were lost"
)
SHOWN_ONCE_PENDING = (
    "labels are shown only once; the units are not settled yet; make new units if the labels were "
    "lost"
)


def wrong_pepper() -> ApiError:
    return ApiError(
        500, "WRONG_PEPPER", "the API has the wrong pepper; an operator must restore the file"
    )


def checked_pepper(session: Session) -> bytes:
    """The pepper, compared with what this database remembers of it. With another one, no
    genuine scratch code would be accepted. The first start stores what later ones compare."""
    pepper = codes.pepper()
    mine = codes.check_value(pepper)
    remembered = select(PepperVersion.check_value).where(PepperVersion.version == codes.KEY_VERSION)
    stored = session.scalar(remembered)
    if stored is None:
        # Two programs may do this at once: the second waits, and then compares.
        session.execute(
            insert(PepperVersion)
            .values(version=codes.KEY_VERSION, check_value=mine)
            .on_conflict_do_nothing()
        )
        session.commit()
        stored = session.scalar(remembered)
    if not hmac.compare_digest(stored, mine):
        log.error("PEPPER_PATH does not name the pepper that this database was used with")
        raise wrong_pepper()
    return pepper


def ready_batch(
    session: Session, actor: CurrentUser, batch_id: uuid.UUID
) -> tuple[MedicineBatch, Medicine]:
    # The regulator may read every batch, but only its maker adds units to one.
    row = session.execute(
        readable_batches(actor).where(
            MedicineBatch.id == batch_id, Medicine.manufacturer_id == actor.organisation_id
        )
    ).one_or_none()
    # The same answer for no such batch and for another manufacturer's.
    if row is None:
        raise ApiError(404, "NOT_FOUND", "no such batch")
    batch, medicine, _, status, _, _ = row
    # Only its registration counts. Whether a recall forbids more units, the contract decides.
    if status != "COMMITTED":
        raise ApiError(409, "BATCH_NOT_READY", "the batch is not on the ledger yet")
    return batch, medicine


def signed_labels(gateway: GatewayClient, actor: CurrentUser, labels: list[dict]) -> list[str]:
    token = security.create_gateway_token(actor.subject, actor.msp_id, actor.role)
    # Nothing is recorded yet, so the same key can be used again after either error.
    try:
        return gateway.sign_labels(actor.msp_id, token, labels)
    except LedgerRefused as refused:
        raise ledger.failure(refused.code, refused.message) from None
    except LedgerUnavailable:
        # A code of its own: LEDGER_UNAVAILABLE says that the failure is recorded under the key.
        raise ApiError(
            503, "LABELS_UNAVAILABLE", "the labels could not be signed; nothing was written"
        ) from None


def repeated_group(
    session: Session, actor: CurrentUser, key: uuid.UUID, outcome: ledger.Outcome
) -> UnitGroupOut:
    group_id = uuid.UUID(outcome.entity_id)
    unit_codes = session.scalars(
        select(MedicineUnit.unit_code).where(MedicineUnit.group_id == group_id)
    ).all()
    if not unit_codes:
        # The reconcile command has removed the group since the row was read.
        ledger.raise_if_failed(ledger.by_key(session, ledger.stored_key(actor, key)))
        raise ApiError(404, "NOT_FOUND", "no such group of units")
    return UnitGroupOut(
        group_id=group_id,
        status=outcome.status,
        tx_id=outcome.tx_id,
        unit_codes=sorted(unit_codes),
        labels=None,
        message=SHOWN_ONCE if outcome.status == "COMMITTED" else SHOWN_ONCE_PENDING,
    )


def register_units(
    session: Session,
    gateway: GatewayClient,
    actor: CurrentUser,
    key: uuid.UUID,
    batch_id: uuid.UUID,
    count: int,
) -> UnitGroupOut:
    request = {"batchId": str(batch_id), "count": count}
    if outcome := ledger.known(session, actor, key=key, operation=REGISTER_UNITS, request=request):
        return repeated_group(session, actor, key, outcome)

    batch, medicine = ready_batch(session, actor, batch_id)
    # What is printed. It cannot change before the units are saved: the API edits no batch and
    # no medicine, and its database role may not (app/migrate.py).
    printed = {
        "medicineCode": medicine.code,
        "batchNo": batch.batch_no,
        "expiryDate": batch.expiry_date.isoformat(),
    }
    pepper = checked_pepper(session)
    verify_url = get_settings().verify_url
    session.rollback()  # no transaction while the gateway signs

    # Sorted, so that a repeated key gives them in the same order.
    unit_codes = sorted(codes.new_unit_code() for _ in range(count))
    # The plain codes stay in this function. Only their verifiers go further.
    scratch_codes = [codes.new_scratch_code() for _ in unit_codes]
    verifiers = [
        codes.verifier(pepper, unit_code, code)
        for unit_code, code in zip(unit_codes, scratch_codes, strict=True)
    ]
    signed = signed_labels(gateway, actor, [{"unitId": each} | printed for each in unit_codes])
    group_id = uuid.uuid4()

    def prepare(row_id: uuid.UUID) -> dict:
        batch, medicine = ready_batch(session, actor, batch_id)
        # The models have no relationship(), so each flush puts the parents first.
        session.add(UnitGroup(id=group_id, batch_id=batch.id, created_by=actor.id, size=count))
        session.flush()
        units = []
        for unit_code, verifier in zip(unit_codes, verifiers, strict=True):
            unit = MedicineUnit(
                id=uuid.uuid4(),
                unit_code=unit_code,
                batch_id=batch.id,
                group_id=group_id,
                owner_id_cache=actor.organisation_id,
                status_cache="REGISTERED",
                pending_tx_id=row_id,
            )
            unit.data_hash = unit_hash(unit, batch, medicine, verifier)
            units.append(unit)
        session.add_all(units)
        session.flush()
        session.add_all(
            ScratchVerifier(unit_id=unit.id, verifier=verifier, key_version=codes.KEY_VERSION)
            for unit, verifier in zip(units, verifiers, strict=True)
        )
        return {
            "batchId": str(batch_id),
            "unitsJson": [{"unitId": unit.unit_code, "dataHash": unit.data_hash} for unit in units],
        }

    outcome = ledger.submit(
        session,
        gateway,
        actor,
        key=key,
        operation=REGISTER_UNITS,
        request=request,
        entity_type=ledger.UNIT_GROUP,
        entity_id=str(group_id),
        action="units.register",
        prepare=prepare,
    )
    if outcome.replayed:
        # Another request with this key was first. These codes belong to no unit.
        return repeated_group(session, actor, key, outcome)
    # Made from what is in memory, as in create_batch: after a commit on Fabric, a database that
    # has stopped answering must not cost the labels.
    return UnitGroupOut(
        group_id=group_id,
        status=outcome.status,
        tx_id=outcome.tx_id,
        unit_codes=unit_codes,
        labels=[
            LabelOut(unit_code=unit_code, qr_text=f"{verify_url}#{text}", scratch_code=code)
            for unit_code, text, code in zip(unit_codes, signed, scratch_codes, strict=True)
        ],
        message=None if outcome.status == "COMMITTED" else PROVISIONAL,
    )


def arriving(organisation_id: uuid.UUID):
    """Of a unit: an acceptance that will make it this organisation's is not settled yet."""
    return (
        exists()
        .where(
            BlockchainTransaction.id == MedicineUnit.pending_tx_id,
            BlockchainTransaction.function_name == ACCEPT,
            Shipment.id == cast(BlockchainTransaction.entity_id, Uuid),
            Shipment.to_org_id == organisation_id,
        )
        .correlate(MedicineUnit)
    )


def own_units(session: Session, actor: CurrentUser, unit_codes: list[str]) -> list:
    """(id, unit_code) of these units, in the order of the codes, if our copy says that all are
    the user's organisation's.

    That copy authorises nothing. It keeps others from holding a unit with a request that the
    contract would refuse, and from learning that its code exists.
    """
    units = session.execute(
        select(
            MedicineUnit.id,
            MedicineUnit.unit_code,
            MedicineUnit.owner_id_cache,
            arriving(actor.organisation_id).label("arriving"),
        )
        .where(MedicineUnit.unit_code.in_(unit_codes))
        .order_by(MedicineUnit.unit_code)
    ).all()
    others = [unit for unit in units if unit.owner_id_cache != actor.organisation_id]
    if len(units) == len(unit_codes) and others and all(unit.arriving for unit in others):
        raise ApiError(
            409, "CHANGE_PENDING", "an earlier change is not settled yet; try again later"
        )
    if len(units) != len(unit_codes) or others:
        raise ApiError(404, "NOT_FOUND", "no such unit")
    return units


def take_own(
    session: Session, actor: CurrentUser, unit_codes: list[str], row_id: uuid.UUID
) -> list:
    """ledger.take() for units that must be the user's own. Returns them as own_units does."""
    units = own_units(session, actor, unit_codes)
    ledger.take(session, MedicineUnit, [unit.id for unit in units], row_id)
    # Again, now that they are locked: an acceptance may have settled since they were read.
    own_units(session, actor, unit_codes)
    return units


def list_units(
    session: Session,
    actor: CurrentUser,
    batch_id: uuid.UUID | None,
    status: str | None,
    unit_code: str | None,
    limit: int,
    offset: int,
) -> list[UnitOut]:
    query = (
        select(
            MedicineUnit.unit_code,
            MedicineUnit.batch_id,
            Medicine.code.label("medicine_code"),
            Medicine.brand_name,
            MedicineBatch.batch_no,
            MedicineBatch.expiry_date,
            Organisation.msp_id.label("owner_msp"),
            MedicineUnit.status_cache.label("status"),
            MedicineUnit.pending_tx_id.is_not(None).label("pending"),
            MedicineUnit.synced_at,
            in_force(MedicineUnit.batch_id).label("recalled"),
        )
        .join(MedicineBatch, MedicineBatch.id == MedicineUnit.batch_id)
        .join(Medicine, Medicine.id == MedicineBatch.medicine_id)
        .join(Organisation, Organisation.id == MedicineUnit.owner_id_cache)
    )
    if actor.role != "REGULATOR":
        query = query.where(MedicineUnit.owner_id_cache == actor.organisation_id)
    if batch_id:
        query = query.where(MedicineUnit.batch_id == batch_id)
    if status:
        query = query.where(MedicineUnit.status_cache == status)
    if unit_code:
        query = query.where(MedicineUnit.unit_code == unit_code)
    rows = session.execute(query.order_by(MedicineUnit.unit_code).limit(limit).offset(offset))
    return [UnitOut(**row._mapping) for row in rows]


def find_record(session: Session, unit_code: str) -> Row | None:
    """Our whole record of a pack: all that its hash and its batch's hash cover."""
    return session.execute(
        select(
            MedicineUnit,
            MedicineBatch,
            Medicine,
            Organisation.msp_id,
            Organisation.name,
            ScratchVerifier.verifier,
        )
        .join(MedicineBatch, MedicineBatch.id == MedicineUnit.batch_id)
        .join(Medicine, Medicine.id == MedicineBatch.medicine_id)
        .join(Organisation, Organisation.id == Medicine.manufacturer_id)
        .outerjoin(ScratchVerifier, ScratchVerifier.unit_id == MedicineUnit.id)
        .where(MedicineUnit.unit_code == unit_code)
    ).one_or_none()


@dataclass(frozen=True)
class ExpectedHashes:
    """What our record of a pack says the ledger should hold."""

    batch_id: str
    # None without a verifier: the hash cannot be made then.
    of_unit: str | None
    of_batch: str


def expected_hashes(row: Row) -> ExpectedHashes:
    """For a row of find_record(), before the rows are let go."""
    unit, batch, medicine, manufacturer_msp, _, verifier = row
    return ExpectedHashes(
        batch_id=str(batch.id),
        of_unit=None if verifier is None else unit_hash(unit, batch, medicine, verifier),
        of_batch=batch_hash(batch, medicine, manufacturer_msp),
    )


def record_matches(
    read: ledger.Read, expected: ExpectedHashes, data_hash: str, on_batch: str
) -> bool | None:
    """Whether our record of a pack and of its batch has the ledger's hashes. data_hash and
    on_batch are the pack's on the ledger; the batch's is read here. None if it cannot be."""
    # The unit's hash does not cover which batch it is in, so that is compared too.
    if data_hash != expected.of_unit or on_batch != expected.batch_id:
        return False
    try:
        recorded = read("GetBatch", {"batchId": expected.batch_id})["dataHash"]
    except (LedgerRefused, LedgerUnavailable, KeyError, TypeError):
        return None
    return recorded == expected.of_batch if isinstance(recorded, str) else None


def unit_history(
    session: Session, gateway: GatewayClient, actor: CurrentUser, unit_code: str
) -> HistoryOut:
    row = find_record(session, unit_code)
    # The same answer for no such unit and for one that another holds.
    if row is None or not (
        actor.role == "REGULATOR" or row.MedicineUnit.owner_id_cache == actor.organisation_id
    ):
        raise ApiError(404, "NOT_FOUND", "no such unit")
    expected = expected_hashes(row)
    session.rollback()  # no transaction while the ledger is read

    read = ledger.reader(gateway, actor)
    unreadable = ledger.failure("LEDGER_UNAVAILABLE", "the ledger could not be read")
    try:
        history = read("GetMedicineHistory", {"unitId": unit_code})
    except LedgerRefused as refused:
        raise ledger.failure(refused.code, refused.message) from None
    except LedgerUnavailable:
        raise unreadable from None
    try:
        entries = [
            HistoryEntryOut(
                tx_id=entry["txId"],
                timestamp=entry["timestamp"],
                owner_msp=entry["unit"]["ownerMsp"],
                status=entry["unit"]["status"],
                shipment_id=entry["unit"]["currentShipmentId"] or None,
            )
            for entry in history
        ]
        now = history[-1]["unit"]
        data_hash, on_batch = now["dataHash"], now["batchId"]
        if not isinstance(data_hash, str):
            raise TypeError("dataHash is not text")
    except (KeyError, IndexError, TypeError, ValueError):
        # Not the history of a unit. "from None": the error could quote the answer.
        log.warning("unusable history from the gateway of %s", actor.msp_id)
        raise unreadable from None

    matches = record_matches(read, expected, data_hash, on_batch)
    return HistoryOut(unit_code=unit_code, record_matches=matches, entries=entries)
