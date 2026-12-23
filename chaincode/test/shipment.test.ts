import { deepStrictEqual, strictEqual } from 'node:assert';
import { beforeEach, test } from 'node:test';
import { contracts } from '../src';
import { MedicineContract } from '../src/medicine';
import type { Shipment, Unit } from '../src/model';
import { OrganisationContract } from '../src/organisation';
import { ShipmentContract } from '../src/shipment';
import { find } from '../src/support';
import { FakeLedger } from './fake';
import { ledgerHelpers } from './helpers';

const org = new OrganisationContract();
const medicine = new MedicineContract();
const shipments = new ShipmentContract();
const HASH = 'a'.repeat(64);
const REASON = 'b'.repeat(64);
const MAKER = 'ManufacturerMSP';
const DIST = 'DistributorMSP';
const PHARM = 'PharmacyMSP';
let ledger: FakeLedger;
const { lastEvent, setRecall, refused } = ledgerHelpers(() => ledger);

beforeEach(async () => {
    ledger = new FakeLedger();
    await ledger.run('RegulatorMSP', c => org.InitLedger(c, ''));
    for (const [mspId, role] of [[MAKER, 'MANUFACTURER'], [DIST, 'DISTRIBUTOR'], [PHARM, 'PHARMACY']]) {
        await ledger.run(mspId, c => org.RegisterOrganisation(c, role, ''));
        await ledger.run('RegulatorMSP', c => org.ApproveOrganisation(c, mspId));
    }
    await ledger.run(MAKER, c => medicine.RegisterMedicineBatch(c, 'batch-001', HASH, '2028-01-31'));
    await register('batch-001', 'unit-0001', 'unit-0002');
});

const register = (batchId: string, ...ids: string[]) => ledger.run(MAKER, c => medicine.RegisterMedicineUnits(
    c, batchId, JSON.stringify(ids.map(unitId => ({ unitId, dataHash: HASH })))));
const shipJson = (by: string, shipmentId: string, to: string, json: string) =>
    ledger.run(by, c => shipments.TransferMedicine(c, shipmentId, to, json));
const ship = (by: string, shipmentId: string, to: string, ...ids: string[]) =>
    shipJson(by, shipmentId, to, JSON.stringify(ids.length ? ids : ['unit-0001', 'unit-0002']));
const accept = (by: string, shipmentId: string) => ledger.run(by, c => shipments.AcceptShipment(c, shipmentId));
const reject = (by: string, shipmentId: string, reason = REASON) =>
    ledger.run(by, c => shipments.RejectShipment(c, shipmentId, reason));
const cancel = (by: string, shipmentId: string, reason = REASON) =>
    ledger.run(by, c => shipments.CancelShipment(c, shipmentId, reason));
const suspend = (mspId: string) => ledger.run('RegulatorMSP', c => org.SuspendOrganisation(c, mspId));
const unit = (id: string) => ledger.run('RegulatorMSP', c => find<Unit>(c, 'UNIT', id));
const shipment = (id: string) => ledger.run('RegulatorMSP', c => find<Shipment>(c, 'SHIP', id));
// Checks that both starting units have the given owner, status and shipment.
const unitsAre = async (ownerMsp: string, status: Unit['status'], currentShipmentId: string) => {
    for (const unitId of ['unit-0001', 'unit-0002']) {
        deepStrictEqual(await unit(unitId),
            { unitId, batchId: 'batch-001', ownerMsp, status, dataHash: HASH, currentShipmentId });
    }
};

test('the shipment contract is deployed', () => {
    strictEqual(contracts.includes(ShipmentContract), true);
});

test('a unit moves manufacturer to distributor to pharmacy', async () => {
    const parties = { shipmentId: 'ship-0001', fromMsp: MAKER, toMsp: DIST };
    await ship(MAKER, 'ship-0001', DIST);
    deepStrictEqual(lastEvent(), ['ShipmentCreated', { ...parties, count: 2 }]);
    deepStrictEqual(await shipment('ship-0001'),
        { ...parties, unitIds: ['unit-0001', 'unit-0002'], status: 'OPEN', reasonHash: '' });

    await accept(DIST, 'ship-0001');
    deepStrictEqual(lastEvent(), ['ShipmentAccepted', { ...parties, count: 2 }]);
    strictEqual((await shipment('ship-0001'))?.status, 'ACCEPTED');
    await unitsAre(DIST, 'AT_DISTRIBUTOR', '');

    await ship(DIST, 'ship-0002', PHARM);
    await accept(PHARM, 'ship-0002');
    await unitsAre(PHARM, 'AT_PHARMACY', '');
});

test('the sender still owns units in transit', async () => {
    await ship(MAKER, 'ship-0001', DIST);
    await unitsAre(MAKER, 'IN_TRANSIT', 'ship-0001');
});

test('a manufacturer cannot ship straight to a pharmacy', async () => {
    await refused(() => ship(MAKER, 'ship-0001', PHARM), /^Error: INVALID_ROUTE/);
});

test('shipments cannot go backwards or sideways', async () => {
    for (const [by, to] of [[MAKER, MAKER], [MAKER, 'RegulatorMSP'], [DIST, MAKER], [DIST, DIST]]) {
        await refused(() => ship(by, 'ship-0001', to), /^Error: INVALID_ROUTE/, `${by} to ${to}`);
    }
});

test('only a manufacturer or distributor can ship', async () => {
    for (const by of [PHARM, 'RegulatorMSP']) {
        await refused(() => ship(by, 'ship-0001', DIST), /^Error: UNAUTHORISED/, by);
    }
});

test('an organisation cannot ship units it does not own', async () => {
    await refused(() => ship(DIST, 'ship-0001', PHARM), /^Error: NOT_OWNER/);
});

test('units already in transit cannot be shipped again', async () => {
    await ship(MAKER, 'ship-0001', DIST);
    await refused(() => ship(MAKER, 'ship-0002', DIST), /^Error: INVALID_STATE/);
});

test('a used shipment ID is refused', async () => {
    await ship(MAKER, 'ship-0001', DIST, 'unit-0001');
    await refused(() => ship(MAKER, 'ship-0001', DIST, 'unit-0002'), /^Error: ALREADY_EXISTS/);
});

test('the receiver must be approved', async () => {
    await suspend(DIST);
    await refused(() => ship(MAKER, 'ship-0001', DIST), /^Error: ORG_NOT_APPROVED/);
});

test('the receiver must be registered', async () => {
    await refused(() => ship(MAKER, 'ship-0001', 'UnknownMSP'), /^Error: NOT_FOUND/);
});

test('a suspended organisation cannot ship, accept or reject', async () => {
    await ship(MAKER, 'ship-0001', DIST, 'unit-0001');
    await suspend(DIST);
    await refused(() => accept(DIST, 'ship-0001'), /^Error: ORG_NOT_APPROVED/);
    await refused(() => reject(DIST, 'ship-0001'), /^Error: ORG_NOT_APPROVED/);
    await suspend(MAKER);
    await refused(() => ship(MAKER, 'ship-0002', DIST, 'unit-0002'), /^Error: ORG_NOT_APPROVED/);
});

test('only the named receiver can accept', async () => {
    await ship(MAKER, 'ship-0001', DIST);
    for (const by of [MAKER, PHARM, 'RegulatorMSP']) {
        await refused(() => accept(by, 'ship-0001'), /^Error: UNAUTHORISED/, by);
        await refused(() => reject(by, 'ship-0001'), /^Error: UNAUTHORISED/, by);
    }
});

test('a shipment cannot be accepted twice', async () => {
    await ship(MAKER, 'ship-0001', DIST);
    await accept(DIST, 'ship-0001');
    await refused(() => accept(DIST, 'ship-0001'), /^Error: INVALID_STATE/);
    await refused(() => reject(DIST, 'ship-0001'), /^Error: INVALID_STATE/);
});

test('a rejected shipment cannot be accepted or rejected again', async () => {
    await ship(MAKER, 'ship-0001', DIST);
    await reject(DIST, 'ship-0001');
    await refused(() => accept(DIST, 'ship-0001'), /^Error: INVALID_STATE/);
    await refused(() => reject(DIST, 'ship-0001'), /^Error: INVALID_STATE/);
});

test('rejection returns units to the sender state', async () => {
    const first = { shipmentId: 'ship-0001', fromMsp: MAKER, toMsp: DIST };
    await ship(MAKER, 'ship-0001', DIST);
    await reject(DIST, 'ship-0001');
    deepStrictEqual(lastEvent(), ['ShipmentRejected', { ...first, count: 2 }]);
    deepStrictEqual(await shipment('ship-0001'),
        { ...first, unitIds: ['unit-0001', 'unit-0002'], status: 'REJECTED', reasonHash: REASON });
    await unitsAre(MAKER, 'REGISTERED', '');

    await ship(MAKER, 'ship-0002', DIST);
    await accept(DIST, 'ship-0002');
    await ship(DIST, 'ship-0003', PHARM);
    await reject(PHARM, 'ship-0003');
    await unitsAre(DIST, 'AT_DISTRIBUTOR', '');
});

test('a shipment from a suspended sender can still be rejected', async () => {
    await ship(MAKER, 'ship-0001', DIST);
    await suspend(MAKER);
    await reject(DIST, 'ship-0001');
    await unitsAre(MAKER, 'REGISTERED', '');
});

test('the same unit twice in one shipment is refused', async () => {
    await refused(() => ship(MAKER, 'ship-0001', DIST, 'unit-0001', 'unit-0001'), /^Error: INVALID_INPUT/);
});

test('a later invalid unit means nothing is written', async () => {
    await refused(() => ship(MAKER, 'ship-0001', DIST, 'unit-0001', 'unit-9999'), /^Error: NOT_FOUND/);
});

test('an unknown shipment is refused', async () => {
    await refused(() => accept(DIST, 'ship-9999'), /^Error: NOT_FOUND/);
    await refused(() => reject(DIST, 'ship-9999'), /^Error: NOT_FOUND/);
});

test('bad shipment inputs are refused', async () => {
    const good = '["unit-0001"]';
    await refused(() => shipJson(MAKER, 'short', DIST, good), /^Error: INVALID_INPUT/);
    await refused(() => shipJson(MAKER, 'ship-0001', 'not an msp', good), /^Error: INVALID_INPUT/);
    for (const json of ['not json', '[]', '{}', '[12345678]', '[["unit-0001"]]', '[null]', '["short"]']) {
        await refused(() => shipJson(MAKER, 'ship-0001', DIST, json), /^Error: INVALID_INPUT/, json);
    }
    await refused(() => shipJson(MAKER, 'ship-0001', DIST, JSON.stringify(Array(101).fill('unit-0001'))),
        /^Error: GROUP_TOO_LARGE/);
    await ship(MAKER, 'ship-0001', DIST);
    await refused(() => accept(DIST, 'short'), /^Error: INVALID_INPUT/);
    await refused(() => reject(DIST, 'short'), /^Error: INVALID_INPUT/);
    await refused(() => reject(DIST, 'ship-0001', 'abc'), /^Error: INVALID_INPUT/);
});

test('a recalled batch cannot be shipped', async () => {
    // The recalled unit comes second, from a different batch.
    await ledger.run(MAKER, c => medicine.RegisterMedicineBatch(c, 'batch-002', HASH, '2028-01-31'));
    await register('batch-002', 'unit-0003');
    await setRecall('RECALLED', 'batch-002');
    await refused(() => ship(MAKER, 'ship-0001', DIST, 'unit-0001', 'unit-0003'), /^Error: RECALLED/);
});

test('a recalled shipment cannot be accepted but can be rejected', async () => {
    await ship(MAKER, 'ship-0001', DIST);
    await setRecall('RECALLED');
    await refused(() => accept(DIST, 'ship-0001'), /^Error: RECALLED/);
    await reject(DIST, 'ship-0001');
    await unitsAre(MAKER, 'REGISTERED', '');
});

test('a recall that is only requested does not stop a shipment', async () => {
    await setRecall('REQUESTED');
    await ship(MAKER, 'ship-0001', DIST);
    await accept(DIST, 'ship-0001');
    await unitsAre(DIST, 'AT_DISTRIBUTOR', '');
});

// Decided rule: suspension stops new trade, but these goods are already on the way.
test('a shipment from a suspended sender can still be accepted', async () => {
    await ship(MAKER, 'ship-0001', DIST);
    await suspend(MAKER);
    await accept(DIST, 'ship-0001');
    await unitsAre(DIST, 'AT_DISTRIBUTOR', '');
});

test('the sender can cancel an open shipment, even if the receiver is suspended', async () => {
    const parties = { shipmentId: 'ship-0001', fromMsp: MAKER, toMsp: DIST };
    await ship(MAKER, 'ship-0001', DIST);
    await suspend(DIST);
    await cancel(MAKER, 'ship-0001');
    deepStrictEqual(lastEvent(), ['ShipmentCancelled', { ...parties, count: 2 }]);
    deepStrictEqual(await shipment('ship-0001'),
        { ...parties, unitIds: ['unit-0001', 'unit-0002'], status: 'CANCELLED', reasonHash: REASON });
    await unitsAre(MAKER, 'REGISTERED', '');
});

test('a distributor cancel returns units to the distributor, which can ship them again', async () => {
    await ship(MAKER, 'ship-0001', DIST);
    await accept(DIST, 'ship-0001');
    await ship(DIST, 'ship-0002', PHARM);
    await cancel(DIST, 'ship-0002');
    await unitsAre(DIST, 'AT_DISTRIBUTOR', '');
    await ship(DIST, 'ship-0003', PHARM);
    await accept(PHARM, 'ship-0003');
    await unitsAre(PHARM, 'AT_PHARMACY', '');
});

test('only the sender can cancel', async () => {
    await ship(MAKER, 'ship-0001', DIST);
    // The receiver, another sender-type organisation and roles that never ship.
    for (const by of [DIST, PHARM, 'RegulatorMSP']) {
        await refused(() => cancel(by, 'ship-0001'), /^Error: UNAUTHORISED/, by);
    }
    await suspend(MAKER);
    await refused(() => cancel(MAKER, 'ship-0001'), /^Error: ORG_NOT_APPROVED/);
});

test('a recalled batch does not block a cancel', async () => {
    await ship(MAKER, 'ship-0001', DIST);
    await setRecall('RECALLED');
    await cancel(MAKER, 'ship-0001');
    await unitsAre(MAKER, 'REGISTERED', '');
});

test('an accepted or rejected shipment cannot be cancelled', async () => {
    await ship(MAKER, 'ship-0001', DIST, 'unit-0001');
    await accept(DIST, 'ship-0001');
    await refused(() => cancel(MAKER, 'ship-0001'), /^Error: INVALID_STATE/);
    await ship(MAKER, 'ship-0002', DIST, 'unit-0002');
    await reject(DIST, 'ship-0002');
    await refused(() => cancel(MAKER, 'ship-0002'), /^Error: INVALID_STATE/);
});

test('a cancelled shipment is closed', async () => {
    await ship(MAKER, 'ship-0001', DIST);
    await cancel(MAKER, 'ship-0001');
    await refused(() => cancel(MAKER, 'ship-0001'), /^Error: INVALID_STATE/);
    await refused(() => accept(DIST, 'ship-0001'), /^Error: INVALID_STATE/);
    await refused(() => reject(DIST, 'ship-0001'), /^Error: INVALID_STATE/);
    await ship(MAKER, 'ship-0002', DIST);
    await unitsAre(MAKER, 'IN_TRANSIT', 'ship-0002');
});

test('a cancel needs a known shipment and a reason hash', async () => {
    await refused(() => cancel(MAKER, 'ship-9999'), /^Error: NOT_FOUND/);
    await refused(() => cancel(MAKER, 'short'), /^Error: INVALID_INPUT/);
    await ship(MAKER, 'ship-0001', DIST);
    await refused(() => cancel(MAKER, 'ship-0001', 'abc'), /^Error: INVALID_INPUT/);
});

test('an approved organisation of any role can read a shipment', async () => {
    await ship(MAKER, 'ship-0001', DIST);
    const stored = await shipment('ship-0001');
    const read = (by: string, id = 'ship-0001') => ledger.run(by, c => shipments.GetShipment(c, id));
    for (const by of [MAKER, DIST, PHARM, 'RegulatorMSP']) {
        deepStrictEqual(JSON.parse(await read(by)), stored, by);
    }
    await refused(() => read('OtherMSP'), /^Error: UNAUTHORISED/);
    await refused(() => read(MAKER, 'ship-9999'), /^Error: NOT_FOUND/);
    await refused(() => read(MAKER, 'short'), /^Error: INVALID_INPUT/);
    await suspend(PHARM);
    await refused(() => read(PHARM), /^Error: ORG_NOT_APPROVED/);
});
