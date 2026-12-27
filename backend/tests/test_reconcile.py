import uuid
from contextlib import nullcontext
from datetime import date, timedelta

import httpx
import jwt
import pytest
from conftest import browser, log_in, make_user, refusal
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import OperationalError
from test_batches import body, key, make_medicine

from app import reconcile
from app.core import security
from app.core.db import get_engine
from app.models import (
    BlockchainTransaction,
    MedicineBatch,
    MedicineUnit,
    Organisation,
    Redemption,
    UnitGroup,
)
from app.services import ledger as service
from app.services.effects import REDEEM
from app.services.users import service_actor

MAKER = "clerk@manufacturer.medishield.example"
REGULATOR = "clerk@regulator.medishield.example"
UNKNOWN = refusal(504, "COMMIT_UNKNOWN")


def add_sold_unit(db, medicine_id, user, unit_code: str = "PACK1") -> uuid.UUID:
    """A pack that our copy shows as sold. Returns its ID."""
    batch = MedicineBatch(
        medicine_id=medicine_id,
        batch_no=f"of-{unit_code}",
        manufacture_date=date(2026, 1, 1),
        expiry_date=date(2028, 1, 1),
        data_hash="0" * 64,
    )
    db.add(batch)
    db.flush()
    group = UnitGroup(batch_id=batch.id, created_by=user.id, size=1)
    db.add(group)
    db.flush()
    unit = MedicineUnit(
        unit_code=unit_code,
        batch_id=batch.id,
        group_id=group.id,
        data_hash="0" * 64,
        owner_id_cache=user.organisation_id,
        status_cache="SOLD",
    )
    db.add(unit)
    db.commit()
    return unit.id


def redeem(session, gateway, unit_id, unit_code: str = "PACK1", new_row: bool = True):
    """The ledger write of a buyer's check. Nobody is signed in."""

    def prepare(row_id):
        service.take(session, MedicineUnit, [unit_id], row_id)
        if new_row:
            session.add(Redemption(id=row_id, unit_id=unit_id, device_hash="a" * 64))
        return {"unitId": unit_code}

    return service.submit(
        session, gateway, service_actor(session), key=uuid.uuid4(), operation=REDEEM,
        request={"unitCode": unit_code}, entity_type=service.UNIT, entity_id=unit_code,
        action="unit.redeem", prepare=prepare,
    )  # fmt: skip


def endorsed(call):
    """A 504 as the gateway sends it, with the ID of the endorsed transaction."""
    return refusal(504, "COMMIT_UNKNOWN", txId=f"tx-{uuid.uuid4()}")(call)


def status_is(status: str):
    return lambda call: httpx.Response(200, json={"result": {"status": status}, "txId": None})


def each_gateway(maker, regulator, distributor="NOT_FOUND", pharmacy="NOT_FOUND"):
    """Each is a data hash, a code the gateway refuses with, or "STOPPED"."""

    def answer(call):
        said = {
            "ManufacturerMSP": maker,
            "RegulatorMSP": regulator,
            "DistributorMSP": distributor,
            "PharmacyMSP": pharmacy,
        }[call.msp_id]
        if said == "STOPPED":
            raise httpx.ConnectError("refused")
        if said.isupper():
            return refusal(404 if said == "NOT_FOUND" else 403, said)(call)
        return on_ledger(said)(call)

    return answer


@pytest.fixture
def world(app, db, ledger, monkeypatch, capsys):
    """Signed-in users, and the command run on the test's session and the fake gateways."""
    maker = make_user(db, MAKER)
    make_user(db, REGULATOR, "RegulatorMSP", "REGULATOR")
    make_user(db, "clerk@distributor.medishield.example", "DistributorMSP", "DISTRIBUTOR")
    make_user(db, "clerk@pharmacy.medishield.example", "PharmacyMSP", "PHARMACY")
    medicine_id = make_medicine(db, maker.organisation_id).id
    monkeypatch.setattr(reconcile, "Session", lambda engine: nullcontext(db))
    monkeypatch.setattr(reconcile, "GatewayClient", ledger.client)

    class World:
        def pending_batch(self, batch_no: str = "B-1", minutes: int = 6) -> MedicineBatch:
            client = browser(app)
            log_in(client, MAKER)
            ledger.answer = UNKNOWN
            response = client.post(
                "/api/v1/batches", json=body(medicine_id, batch_no), headers=key()
            )
            assert response.status_code == 202
            self.age(response.json()["id"], minutes)
            return db.get(MedicineBatch, uuid.UUID(response.json()["id"]))

        def pending_change(
            self, action: str, msp_id: str = "PharmacyMSP", answer=endorsed, minutes: int = 6
        ) -> str:
            client = browser(app)
            log_in(client, REGULATOR)
            target = str(db.scalar(select(Organisation.id).where(Organisation.msp_id == msp_id)))
            ledger.answer = answer
            response = client.post(f"/api/v1/organisations/{target}/{action}", headers=key())
            assert response.status_code in (202, 409)
            self.age(target, minutes)
            return target

        def change(
            self, target: str, action: str, minutes: int, status="COMMITTED", tx_id=None
        ) -> uuid.UUID:
            """A row written straight into the records."""
            row = BlockchainTransaction(
                function_name=f"{action.title()}Organisation",
                entity_type="organisation",
                entity_id=target,
                idempotency_key=uuid.uuid4(),
                request_hash="0" * 64,
                status=status,
                tx_id=tx_id,
                created_at=func.now() - timedelta(minutes=minutes),
            )
            db.add(row)
            db.commit()
            return row.id

        def target(self, msp_id: str = "PharmacyMSP") -> str:
            return str(db.scalar(select(Organisation.id).where(Organisation.msp_id == msp_id)))

        def status(self, row_id: uuid.UUID) -> str:
            db.expire_all()
            return db.get(BlockchainTransaction, row_id).status

        def age(self, entity_id: str, minutes: int) -> None:
            db.execute(
                update(BlockchainTransaction)
                .where(BlockchainTransaction.entity_id == entity_id)
                .values(created_at=func.now() - timedelta(minutes=minutes))
            )
            db.commit()

        def run(self, answer=None) -> tuple[int, str]:
            ledger.calls.clear()
            ledger.answer = answer or ledger.succeed
            capsys.readouterr()
            code = reconcile.main()
            return code, capsys.readouterr().out

        def row(self, entity) -> BlockchainTransaction:
            entity_id = str(getattr(entity, "id", entity))
            return db.scalar(
                select(BlockchainTransaction)
                .where(BlockchainTransaction.entity_id == entity_id)
                .execution_options(populate_existing=True)
            )

        def rows(self, target: str) -> list[BlockchainTransaction]:
            db.expire_all()
            return db.scalars(
                select(BlockchainTransaction)
                .where(BlockchainTransaction.entity_id == target)
                .order_by(BlockchainTransaction.created_at)
            ).all()

        def pending_redemption(self) -> None:
            unit_id = add_sold_unit(db, medicine_id, maker)
            ledger.answer = UNKNOWN
            assert redeem(db, ledger.client(), unit_id).status == "PENDING"
            self.age("PACK1", 6)

        def failed_redemption(self, code: str) -> uuid.UUID:
            """An earlier use of the code that our records call FAILED. Returns the pack's ID."""
            self.pending_redemption()
            first = self.row("PACK1").id
            service.settle(db, first, REDEEM, "FAILED", error_code=code)
            return db.scalar(select(MedicineUnit.id))

        def lost_answers(self):
            ledger.answer = UNKNOWN
            return ledger.client()

        def pack(self) -> tuple[str, bool, int]:
            """Its status here, whether it is locked, and how many redemptions there are."""
            db.expire_all()
            unit = db.scalars(select(MedicineUnit)).one()
            count = db.scalar(select(func.count()).select_from(Redemption))
            return unit.status_cache, unit.pending_tx_id is not None, count

        def batches(self) -> list[uuid.UUID]:
            return db.scalars(select(MedicineBatch.id)).all()

    return World()


def on_ledger(data_hash: str):
    return lambda call: httpx.Response(200, json={"result": {"dataHash": data_hash}, "txId": None})


def ids_only(output: str) -> None:
    for text in ["Calmol", "B-1", "medishield.example", "eyJ"]:
        assert text not in output


def test_a_batch_is_looked_for_on_all_four_gateways(world, ledger):
    batch = world.pending_batch()
    batch_id, data_hash = batch.id, batch.data_hash
    code, output = world.run(on_ledger(data_hash))
    assert code == 0
    assert world.row(batch_id).status == "COMMITTED" and world.batches() == [batch_id]
    assert [(c.msp_id, c.operation, c.args) for c in ledger.calls] == [
        (msp_id, "GetBatch", {"batchId": str(batch_id)})
        for msp_id in ("ManufacturerMSP", "RegulatorMSP", "DistributorMSP", "PharmacyMSP")
    ]
    assert str(batch_id) in output and "COMMITTED" in output and data_hash not in output
    ids_only(output)


SAME, OTHER = "same", "0" * 64


@pytest.mark.parametrize(
    "maker, regulator, outcome",
    [
        (SAME, SAME, "COMMITTED"),
        (SAME, "NOT_FOUND", "COMMITTED"),
        ("NOT_FOUND", SAME, "COMMITTED"),
        ("ORG_NOT_APPROVED", SAME, "COMMITTED"),
        (SAME, "STOPPED", "COMMITTED"),
        (OTHER, "NOT_FOUND", "MISMATCH"),
        ("NOT_FOUND", OTHER, "MISMATCH"),
        (SAME, OTHER, "MISMATCH"),
        ("NOT_FOUND", "NOT_FOUND", "FAILED"),
        ("ORG_NOT_APPROVED", "NOT_FOUND", "FAILED"),
        ("NOT_FOUND", "ORG_NOT_APPROVED", "PENDING"),
        ("NOT_FOUND", "STOPPED", "PENDING"),
        # The distributor and the pharmacy miss it too, so the regulator is not alone.
        ("STOPPED", "NOT_FOUND", "FAILED"),
        ("UNAUTHORISED", "NOT_FOUND", "FAILED"),
    ],
)
def test_what_the_first_two_gateways_say_about_a_batch(world, maker, regulator, outcome):
    batch = world.pending_batch()
    batch_id = batch.id
    maker, regulator = (batch.data_hash if a == SAME else a for a in (maker, regulator))
    code, output = world.run(each_gateway(maker, regulator))
    row = world.row(batch_id)
    status = "PENDING" if outcome == "MISMATCH" else outcome
    assert row.status == status
    assert row.error_code == ("NOT_ON_LEDGER" if outcome == "FAILED" else None)
    assert world.batches() == ([] if outcome == "FAILED" else [batch_id])
    assert code == (0 if outcome in ("COMMITTED", "FAILED") else 1)
    assert str(batch_id) in output and outcome in output
    ids_only(output)


@pytest.mark.parametrize(
    "regulator, distributor, pharmacy, outcome",
    [
        ("NOT_FOUND", "NOT_FOUND", "NOT_FOUND", "FAILED"),
        ("NOT_FOUND", "NOT_FOUND", "STOPPED", "FAILED"),
        ("NOT_FOUND", "STOPPED", "NOT_FOUND", "FAILED"),
        ("NOT_FOUND", "ORG_NOT_APPROVED", "NOT_FOUND", "FAILED"),
        # The regulator's word alone removes nothing: its peer may be behind.
        ("NOT_FOUND", "STOPPED", "STOPPED", "PENDING"),
        ("NOT_FOUND", "ORG_NOT_APPROVED", "ORG_NOT_APPROVED", "PENDING"),
        # Any peer that holds the batch counts, with the same comparison of hashes.
        ("NOT_FOUND", SAME, "NOT_FOUND", "COMMITTED"),
        ("NOT_FOUND", "NOT_FOUND", SAME, "COMMITTED"),
        ("STOPPED", "STOPPED", SAME, "COMMITTED"),
        ("NOT_FOUND", OTHER, "NOT_FOUND", "MISMATCH"),
        ("NOT_FOUND", SAME, OTHER, "MISMATCH"),
        # Without the regulator's NOT_FOUND nothing is removed.
        ("STOPPED", "NOT_FOUND", "NOT_FOUND", "PENDING"),
    ],
)
def test_a_suspended_manufacturer_needs_a_second_witness(
    world, ledger, regulator, distributor, pharmacy, outcome
):
    batch = world.pending_batch()
    batch_id = batch.id
    regulator, distributor, pharmacy = (
        batch.data_hash if a == SAME else a for a in (regulator, distributor, pharmacy)
    )
    answer = each_gateway("ORG_NOT_APPROVED", regulator, distributor, pharmacy)
    code, output = world.run(answer)
    assert world.row(batch_id).status == ("PENDING" if outcome == "MISMATCH" else outcome)
    assert world.batches() == ([] if outcome == "FAILED" else [batch_id])
    assert code == (0 if outcome in ("COMMITTED", "FAILED") else 1)
    assert str(batch_id) in output and outcome in output
    assert [c.msp_id for c in ledger.calls] == [
        "ManufacturerMSP", "RegulatorMSP", "DistributorMSP", "PharmacyMSP",
    ]  # fmt: skip
    ids_only(output)


@pytest.mark.parametrize(
    "distributor, pharmacy, outcome",
    [
        (SAME, "NOT_FOUND", "COMMITTED"),
        ("NOT_FOUND", OTHER, "MISMATCH"),
    ],
)
def test_every_gateway_is_asked_even_if_two_miss_the_batch(world, distributor, pharmacy, outcome):
    batch = world.pending_batch()
    batch_id = batch.id
    said = [batch.data_hash if a == SAME else a for a in (distributor, pharmacy)]
    _, output = world.run(each_gateway("NOT_FOUND", "NOT_FOUND", *said))
    assert world.batches() == [batch_id] and outcome in output
    assert world.row(batch_id).status == ("PENDING" if outcome == "MISMATCH" else outcome)


def test_a_missing_batch_counts_as_already_settled(world, db, ledger):
    batch_id = world.pending_batch().id
    db.execute(delete(MedicineBatch))
    db.commit()
    code, output = world.run()
    assert code == 0 and ledger.calls == []
    assert "already settled" in output and str(batch_id) in output


@pytest.mark.parametrize("broken", ["an answer without a hash", "an unknown function"])
def test_one_unexpected_row_does_not_stop_the_run(world, db, ledger, broken):
    batch_id = world.pending_batch().id
    world.age(str(batch_id), 10)  # the oldest, so it comes first
    target = world.pending_change("approve")
    if broken == "an unknown function":
        db.execute(
            update(BlockchainTransaction)
            .where(BlockchainTransaction.entity_id == str(batch_id))
            .values(function_name="NoSuchFunction")
        )
        db.commit()
    # The default answer to GetBatch has no "dataHash".
    code, output = world.run(status_is("APPROVED"))
    assert code == 1
    assert world.row(batch_id).status == "PENDING" and world.batches() == [batch_id]
    assert world.row(target).status == "COMMITTED"
    reason = "KeyError" if broken == "an answer without a hash" else "does not know"
    assert reason in output
    ids_only(output)


def test_newer_rows_are_left_alone(world, ledger):
    batch_id = world.pending_batch(minutes=4).id
    code, _ = world.run(refusal(404, "NOT_FOUND"))
    assert code == 0 and ledger.calls == []
    assert world.row(batch_id).status == "PENDING" and world.batches() == [batch_id]


def test_with_nothing_pending_it_succeeds(world, ledger):
    assert world.run()[0] == 0 and ledger.calls == []


@pytest.mark.parametrize(
    "action, ledger_status, outcome",
    [
        ("approve", "APPROVED", "COMMITTED"),
        ("approve", "SUSPENDED", "FAILED"),
        ("approve", "PENDING", "FAILED"),
        ("suspend", "SUSPENDED", "COMMITTED"),
        ("suspend", "APPROVED", "FAILED"),
        ("suspend", "PENDING", "FAILED"),
    ],
)
def test_an_endorsed_change_is_settled_from_the_status(
    world, ledger, action, ledger_status, outcome
):
    target = world.pending_change(action)
    code, output = world.run(status_is(ledger_status))
    assert code == 0
    assert world.row(target).status == outcome
    assert [(c.msp_id, c.operation, c.args) for c in ledger.calls] == [
        ("RegulatorMSP", "GetOrganisation", {"mspId": "PharmacyMSP"}),
        ("ManufacturerMSP", "GetOrganisation", {"mspId": "PharmacyMSP"}),
    ]
    assert target in output and outcome in output


@pytest.mark.parametrize(
    "action, before, outcome",
    [
        ("approve", "suspend", "COMMITTED"),
        ("suspend", "approve", "COMMITTED"),
        ("approve", "approve", "PENDING"),
        ("approve", None, "PENDING"),
        ("suspend", None, "PENDING"),
    ],
)
def test_without_a_transaction_id_the_change_before_is_the_evidence(world, action, before, outcome):
    target = world.target()
    if before:
        # An older opposite change must not count: only the last one does.
        world.change(target, "approve" if before == "suspend" else "suspend", 40)
        world.change(target, before, 30)
    row_id = world.change(target, action, 10, status="PENDING")
    code, output = world.run(status_is("APPROVED" if action == "approve" else "SUSPENDED"))
    assert world.status(row_id) == outcome
    assert code == (1 if outcome == "PENDING" else 0)
    if outcome == "PENDING":
        assert str(row_id) in output and "cannot tell" in output


@pytest.mark.parametrize("minutes_after", [-4, -1, 1, 4])
@pytest.mark.parametrize("status", ["APPROVED", "SUSPENDED"])
def test_changes_made_close_together_are_left_to_an_operator(world, minutes_after, status):
    # They may have overlapped, and the rows are in request order, not in the ledger's.
    target = world.target()
    row_id = world.change(target, "approve", 20, status="PENDING", tx_id="tx-lost")
    world.change(target, "suspend", 20 - minutes_after)
    code, output = world.run(status_is(status))
    assert code == 1 and world.status(row_id) == "PENDING"
    assert "within 5 minutes" in output and str(row_id) in output


@pytest.mark.parametrize("status, outcome", [("APPROVED", "PENDING"), ("SUSPENDED", "FAILED")])
def test_after_the_same_change_a_transaction_id_is_no_proof(world, status, outcome):
    # Both may have been endorsed, and only the first one committed.
    target = world.target()
    world.change(target, "approve", 30)
    row_id = world.change(target, "approve", 10, status="PENDING", tx_id="tx-lost")
    world.run(status_is(status))
    assert world.status(row_id) == outcome


def status_from_each(regulator: str, maker: str):
    def answer(call):
        said = {"RegulatorMSP": regulator, "ManufacturerMSP": maker}[call.msp_id]
        if said == "STOPPED":
            raise httpx.ConnectError("refused")
        if said == "NOT_FOUND":
            return refusal(404, said)(call)
        return status_is(said)(call)

    return answer


@pytest.mark.parametrize(
    "regulator, maker",
    [
        ("APPROVED", "SUSPENDED"),
        ("SUSPENDED", "APPROVED"),
        ("APPROVED", "STOPPED"),
        ("STOPPED", "APPROVED"),
        ("APPROVED", "NOT_FOUND"),
        ("STOPPED", "STOPPED"),
    ],
)
def test_one_peer_alone_does_not_decide_the_status(world, regulator, maker):
    target = world.pending_change("approve")
    code, output = world.run(status_from_each(regulator, maker))
    assert code == 1 and world.row(target).status == "PENDING"
    assert target in output


def test_a_later_change_settles_without_the_ledger(world):
    target = world.target()
    row_id = world.change(target, "approve", 30, status="PENDING", tx_id="tx-lost")
    world.change(target, "suspend", 20)
    assert world.run(status_from_each("STOPPED", "STOPPED"))[0] == 0
    assert world.status(row_id) == "COMMITTED"


@pytest.mark.parametrize("applied", [False, True])
def test_after_a_database_error_the_outcome_is_not_claimed(world, db, monkeypatch, applied):
    batch = world.pending_batch()
    batch_id, data_hash = batch.id, batch.data_hash
    settle = service.settle

    def broken(*args, **kwargs):
        if applied:
            settle(*args, **kwargs)  # committed, and then the connection is lost
        raise OperationalError("COMMIT", {}, Exception("secret detail"))

    monkeypatch.setattr(service, "settle", broken)
    code, output = world.run(on_ledger(data_hash))
    assert code == 1
    assert "not confirmed" in output and "run the command again" in output
    assert "OperationalError" in output
    assert "still PENDING" not in output and "secret detail" not in output
    assert world.row(batch_id).status == ("COMMITTED" if applied else "PENDING")


def test_a_lost_approval_followed_by_a_suspension_was_committed(world):
    target = world.target()
    row_id = world.change(target, "approve", 30, status="PENDING", tx_id="tx-lost")
    world.change(target, "suspend", 20)
    assert world.run(status_is("SUSPENDED"))[0] == 0
    assert world.status(row_id) == "COMMITTED"


def test_a_lost_approval_followed_by_a_committed_retry_had_failed(world):
    target = world.target()
    row_id = world.change(target, "approve", 30, status="PENDING", tx_id="tx-lost")
    world.change(target, "approve", 20)
    assert world.run(status_is("APPROVED"))[0] == 0
    assert world.status(row_id) == "FAILED"


@pytest.mark.parametrize("action, outcome", [("approve", "FAILED"), ("suspend", "COMMITTED")])
def test_the_first_later_change_counts_not_the_status_of_today(world, action, outcome):
    target = world.target()
    row_id = world.change(target, action, 30, status="PENDING", tx_id="tx-lost")
    world.change(target, "approve", 20)
    world.change(target, "suspend", 10)
    assert world.run(status_is("SUSPENDED"))[0] == 0
    assert world.status(row_id) == outcome


@pytest.mark.parametrize("earlier", [False, True])
def test_a_refused_approval_that_was_not_recorded_is_never_committed(world, monkeypatch, earlier):
    target = world.target()

    def broken(*args, **kwargs):
        raise OperationalError("UPDATE", {}, Exception("gone"))

    with monkeypatch.context() as patch:
        patch.setattr(service, "settle", broken)
        world.pending_change("approve", answer=refusal(409, "INVALID_STATE"))
    if earlier:
        # Written afterwards: pending_change ages every row of the organisation.
        world.change(target, "approve", 30)
    code, output = world.run(status_is("APPROVED"))
    assert code == 1 and "cannot tell" in output
    statuses = [row.status for row in world.rows(target)]
    assert statuses == (["COMMITTED", "PENDING"] if earlier else ["PENDING"])


@pytest.mark.parametrize("minutes", [6, 1])
def test_two_pending_changes_of_one_organisation_are_both_left(world, minutes):
    target = world.target()
    first = world.change(target, "approve", 30, status="PENDING", tx_id="tx-1")
    second = world.change(target, "suspend", minutes, status="PENDING", tx_id="tx-2")
    other = world.change(
        world.target("RegulatorMSP"), "approve", 20, status="PENDING", tx_id="tx-3"
    )
    code, output = world.run(status_is("APPROVED"))
    assert code == 1
    assert (world.status(first), world.status(second)) == ("PENDING", "PENDING")
    # Another organisation's change is not in the way.
    assert world.status(other) == "COMMITTED"
    assert str(first) in output


@pytest.mark.parametrize("minutes", [30, 7])
def test_a_change_that_an_operator_must_check_is_not_settled(world, db, minutes):
    # The ledger holds it, whatever its row says, and nobody knows since when.
    target = world.target()
    marked = world.change(target, "suspend", minutes, status="FAILED", tx_id="tx-found")
    db.get(BlockchainTransaction, marked).error_code = service.OPERATOR_CHECK_NEEDED
    db.commit()
    row_id = world.change(target, "approve", 20, status="PENDING", tx_id="tx-lost")
    code, output = world.run(status_is("SUSPENDED"))
    assert code == 1 and world.status(row_id) == "PENDING"
    assert str(row_id) in output


def test_a_change_that_starts_while_the_ledger_is_read_is_seen(world):
    target = world.target()
    row_id = world.change(target, "approve", 30, status="PENDING", tx_id="tx-1")

    def meanwhile(call):
        world.change(target, "suspend", 0, status="PENDING")
        return status_is("SUSPENDED")(call)

    assert world.run(meanwhile)[0] == 1
    assert world.status(row_id) == "PENDING"


def stopped(call):
    raise httpx.ConnectError("refused")


@pytest.mark.parametrize("failing", [stopped, refusal(403, "ORG_NOT_APPROVED")])
def test_one_organisation_failing_does_not_stop_the_others(world, ledger, failing):
    batch_id = world.pending_batch().id
    world.age(str(batch_id), 10)  # the oldest, so it comes first
    target = world.pending_change("approve")

    def answer(call):
        if call.operation == "GetBatch":
            return failing(call)
        return status_is("APPROVED")(call)

    code, output = world.run(answer)
    assert code == 1
    assert world.row(batch_id).status == "PENDING" and world.batches() == [batch_id]
    assert world.row(target).status == "COMMITTED"
    assert str(batch_id) in output and target in output


def test_a_row_settled_meanwhile_is_not_overwritten(world, db):
    batch_id = world.pending_batch().id

    def request_finishes_first(call):
        db.execute(update(BlockchainTransaction).values(status="COMMITTED"))
        db.commit()
        return refusal(404, "NOT_FOUND")(call)

    assert world.run(request_finishes_first)[0] == 0
    assert world.row(batch_id).status == "COMMITTED" and world.batches() == [batch_id]


def test_no_connection_is_held_while_the_gateway_is_asked(live, capsys, monkeypatch):
    app, fake, db = live
    make_user(db, REGULATOR, "RegulatorMSP", "REGULATOR")
    make_user(db, "clerk@pharmacy.medishield.example", "PharmacyMSP", "PHARMACY")
    maker = make_user(db, MAKER)
    medicine_id = make_medicine(db, maker.organisation_id).id
    target = str(db.scalar(select(Organisation.id).where(Organisation.msp_id == "PharmacyMSP")))
    db.rollback()  # the test's own session must hold no connection
    client = browser(app)
    log_in(client, REGULATOR)
    in_use = []

    def look(answer):
        def looked(call):
            in_use.append(get_engine().pool.checkedout())
            return answer(call)

        return looked

    fake.answer = look(endorsed)
    assert client.post(f"/api/v1/organisations/{target}/approve", headers=key()).status_code == 202
    manufacturer = browser(app)
    log_in(manufacturer, MAKER)
    fake.answer = look(UNKNOWN)
    new = body(medicine_id)
    batch = manufacturer.post("/api/v1/batches", json=new, headers=key()).json()
    fake.answer = look(status_is("APPROVED"))
    assert client.get("/api/v1/organisations").status_code == 200
    db.execute(update(BlockchainTransaction).values(created_at=func.now() - timedelta(minutes=6)))
    db.commit()
    monkeypatch.setattr(reconcile, "GatewayClient", fake.client)
    data_hash = batch["dataHash"]
    fake.answer = look(
        lambda call: (
            on_ledger(data_hash)(call)
            if call.operation == "GetBatch"
            else status_is("APPROVED")(call)
        )
    )
    assert reconcile.main() == 0
    # Two writes, three organisations in the list, two status and three batch reads.
    assert in_use == [0] * 10


def test_the_token_carries_every_claim_the_gateway_requires(world, ledger):
    batch = world.pending_batch()
    world.run(on_ledger(batch.data_hash))
    maker, regulator, *_ = (
        jwt.decode(
            call.token,
            security.token_key().public_key(),
            algorithms=["ES256"],
            audience="medishield-gateway",
            issuer="medishield-api",
        )
        for call in ledger.calls
    )
    # Each gateway accepts only its own organisation's token.
    assert (regulator["org"], regulator["role"]) == ("RegulatorMSP", "REGULATOR")
    claims = maker
    # The list in gateway/src/token.ts.
    assert set(claims) == {"iss", "aud", "sub", "org", "role", "iat", "exp", "jti"}
    assert (claims["sub"], claims["org"], claims["role"]) == (
        "service:reconcile", "ManufacturerMSP", "MANUFACTURER",
    )  # fmt: skip
    assert claims["exp"] - claims["iat"] == 120


# --- The one use of a scratch code ---


def packs(**said):
    """An "answer": the status of the pack at each peer. A peer that is not named is stopped."""

    def answer(call):
        status = said.get(call.msp_id.removesuffix("MSP").lower())
        return status_is(status)(call) if status else stopped(call)

    return answer


@pytest.mark.parametrize(
    "answer, outcome, pack",
    [
        (packs(regulator="REDEEMED"), "COMMITTED", ("REDEEMED", False, 1)),
        # The regulator's peer is behind: any that shows the change is enough.
        (packs(regulator="SOLD", manufacturer="REDEEMED"), "COMMITTED", ("REDEEMED", False, 1)),
        (packs(regulator="SOLD", pharmacy="SOLD"), "FAILED", ("SOLD", False, 0)),
        (packs(regulator="SOLD"), "PENDING", ("SOLD", True, 1)),
        (packs(manufacturer="SOLD", pharmacy="SOLD"), "PENDING", ("SOLD", True, 1)),
        # It was sold before it was redeemed, so this contradicts our record.
        (packs(regulator="AT_PHARMACY", pharmacy="AT_PHARMACY"), "MISMATCH", ("SOLD", True, 1)),
        (refusal(404, "NOT_FOUND"), "NOT_FOUND", ("SOLD", True, 1)),
    ],
)
def test_a_pending_redemption_is_settled_from_the_ledger(world, ledger, answer, outcome, pack):
    world.pending_redemption()
    code, output = world.run(answer)
    settled = outcome in ("COMMITTED", "FAILED")
    row = world.row("PACK1")
    assert (row.status, code) == ((outcome, 0) if settled else ("PENDING", 1))
    assert row.error_code == ("NOT_ON_LEDGER" if outcome == "FAILED" else None)
    assert outcome in output and world.pack() == pack
    assert {(c.operation, c.args["unitId"]) for c in ledger.calls} == {("VerifyMedicine", "PACK1")}
    assert len(ledger.calls) == 4


@pytest.mark.parametrize("redeemed", [True, False])
def test_the_redemption_of_another_write_never_counts_as_this_one(world, db, ledger, redeemed):
    """The pack was redeemed before this write was sent."""
    world.pending_redemption()
    first = world.row("PACK1").id
    service.settle(db, first, REDEEM, "COMMITTED")
    ledger.answer = UNKNOWN
    unit_id = db.scalar(select(MedicineUnit.id))
    redeem(db, ledger.client(), unit_id, new_row=False)
    world.age("PACK1", 6)
    status = "REDEEMED" if redeemed else "SOLD"
    code, output = world.run(packs(regulator=status, pharmacy=status))
    assert code == (0 if redeemed else 1)
    assert redeemed or "MISMATCH" in output
    by_id = {row.id: (row.status, row.error_code) for row in world.rows("PACK1")}
    assert by_id.pop(first) == ("COMMITTED", None)
    assert list(by_id.values()) == [("FAILED", "NOT_ON_LEDGER") if redeemed else ("PENDING", None)]
    assert world.pack() == ("REDEEMED", not redeemed, 1)


@pytest.mark.parametrize("code", ["NOT_ON_LEDGER", "OPERATOR_CHECK_NEEDED"])
@pytest.mark.parametrize("found, outcome", [("REDEEMED", "PENDING"), ("SOLD", "FAILED")])
def test_a_redemption_is_not_credited_while_an_earlier_one_is_in_doubt(
    world, db, code, found, outcome
):
    """What the ledger shows may be the earlier one, from another device."""
    unit_id = world.failed_redemption(code)
    redeem(db, world.lost_answers(), unit_id)
    world.age("PACK1", 6)
    exit_code, output = world.run(packs(regulator=found, pharmacy=found))
    second = world.rows("PACK1")[-1]
    assert second.status == outcome
    if outcome == "PENDING":
        assert exit_code == 1 and "an operator must check" in output
        assert world.pack() == ("SOLD", True, 1)
    else:
        # Neither is on the ledger, so nothing is credited and the code can be used again.
        assert exit_code == 0 and world.pack() == ("SOLD", False, 0)


@pytest.mark.parametrize("code", ["RECALLED", "CONFLICT", "LEDGER_UNAVAILABLE"])
def test_an_earlier_redemption_that_the_ledger_refused_is_no_doubt(world, db, code):
    unit_id = world.failed_redemption(code)
    redeem(db, world.lost_answers(), unit_id)
    world.age("PACK1", 6)
    exit_code, _ = world.run(packs(regulator="REDEEMED"))
    assert exit_code == 0 and world.pack() == ("REDEEMED", False, 1)


def test_the_doubt_about_another_pack_does_not_count(world, db):
    unit_id = world.failed_redemption("NOT_ON_LEDGER")
    db.execute(update(BlockchainTransaction).values(entity_id="PACK2"))
    redeem(db, world.lost_answers(), unit_id)
    world.age("PACK1", 6)
    exit_code, _ = world.run(packs(regulator="REDEEMED"))
    assert exit_code == 0 and world.pack() == ("REDEEMED", False, 1)
