import { deepStrictEqual, strictEqual } from 'node:assert';
import { beforeEach, test } from 'node:test';
import { contracts } from '../src';
import { MedicineContract } from '../src/medicine';
import type { Batch, Recall, Unit } from '../src/model';
import { OrganisationContract } from '../src/organisation';
import { RecallContract } from '../src/recall';
import { ShipmentContract } from '../src/shipment';
import { find, save } from '../src/support';
import { VerificationContract } from '../src/verification';
import { FakeLedger } from './fake';
import { ledgerHelpers } from './helpers';

const org = new OrganisationContract();
const medicine = new MedicineContract();
const shipments = new ShipmentContract();
const verification = new VerificationContract();
const recalls = new RecallContract();
const HASH = 'a'.repeat(64);
const WHY = 'b'.repeat(64);
const WHY_NOT = 'c'.repeat(64);
const REG = 'RegulatorMSP';
const MAKER = 'ManufacturerMSP';
const DIST = 'DistributorMSP';
const PHARM = 'PharmacyMSP';
const UNITS = ['unit-0001', 'unit-0002'];
let ledger: FakeLedger;
const { lastEvent, refused } = ledgerHelpers(() => ledger);

// One batch with two units, still at the manufacturer.
beforeEach(async () => {
    ledger = new FakeLedger();
    await ledger.run(REG, c => org.InitLedger(c, ''));
    for (const [mspId, role] of [[MAKER, 'MANUFACTURER'], [DIST, 'DISTRIBUTOR'], [PHARM, 'PHARMACY']]) {
        await ledger.run(mspId, c => org.RegisterOrganisation(c, role, ''));
        await ledger.run(REG, c => org.ApproveOrganisation(c, mspId));
    }
    await ledger.run(MAKER, c => medicine.RegisterMedicineBatch(c, 'batch-001', HASH, '2028-01-31'));
    await ledger.run(MAKER, c => medicine.RegisterMedicineUnits(
        c, 'batch-001', JSON.stringify(UNITS.map(unitId => ({ unitId, dataHash: HASH })))));
});

const request = (by = MAKER, recallId = 'recall-001', batchId = 'batch-001', reasonHash = WHY) =>
    ledger.run(by, c => recalls.RequestRecall(c, recallId, batchId, reasonHash));
const approve = (by = REG, recallId = 'recall-001') => ledger.run(by, c => recalls.ApproveRecall(c, recallId));
const reject = (by = REG, recallId = 'recall-001', reasonHash = WHY_NOT) =>
    ledger.run(by, c => recalls.RejectRecall(c, recallId, reasonHash));
const recall = (id = 'recall-001') => ledger.run(REG, c => find<Recall>(c, 'RECALL', id));
const batch = (id = 'batch-001') => ledger.run(REG, c => find<Batch>(c, 'BATCH', id));
const ship = (from: string, to: string, shipmentId: string) =>
    ledger.run(from, c => shipments.TransferMedicine(c, shipmentId, to, JSON.stringify(UNITS)));
const accept = (by: string, shipmentId: string) => ledger.run(by, c => shipments.AcceptShipment(c, shipmentId));
const stockPharmacy = async () => {
    await ship(MAKER, DIST, 'ship-0001');
    await accept(DIST, 'ship-0001');
    await ship(DIST, PHARM, 'ship-0002');
    await accept(PHARM, 'ship-0002');
};
const sell = () => ledger.run(PHARM, c => verification.RecordSale(c, 'unit-0001'));
const history = async () =>
    JSON.parse(await ledger.run(REG, c => verification.GetMedicineHistory(c, 'unit-0001')));
// Everything a recall must leave alone.
const custody = () => new Map([...ledger.state].filter(([key]) => /^\u0000(UNIT|SHIP)\u0000/.test(key)));

test('the recall contract is deployed', () => {
    strictEqual(contracts.includes(RecallContract), true);
});

test('a manufacturer requests and the regulator approves', async () => {
    const before = await batch();
    await request();
    const open = {
        recallId: 'recall-001', batchId: 'batch-001', requestedBy: MAKER,
        reasonHash: WHY, rejectionReasonHash: '', status: 'OPEN',
    };
    deepStrictEqual(await recall(), open);
    deepStrictEqual(await batch(), { ...before, recallStatus: 'REQUESTED' });
    deepStrictEqual(lastEvent(), ['RecallRequested', { recallId: 'recall-001', batchId: 'batch-001' }]);

    await approve();
    deepStrictEqual(await recall(), { ...open, status: 'APPROVED' });
    deepStrictEqual(await batch(), { ...before, recallStatus: 'RECALLED' });
    deepStrictEqual(lastEvent(), ['RecallApproved', { recallId: 'recall-001', batchId: 'batch-001' }]);
});

test('the regulator can request a recall', async () => {
    await request(REG);
    strictEqual((await recall())?.requestedBy, REG);
    // The design lets the regulator decide its own request.
    await approve();
    strictEqual((await batch())?.recallStatus, 'RECALLED');
});

test('a manufacturer cannot recall another manufacturer batch', async () => {
    const other = { ...await batch(), batchId: 'batch-002', manufacturerMsp: 'OtherMakerMSP' };
    await ledger.run(REG, c => save(c, 'BATCH', 'batch-002', other));
    await refused(() => request(MAKER, 'recall-001', 'batch-002'), /^Error: UNAUTHORISED/);
});

test('only a manufacturer or the regulator can request a recall', async () => {
    for (const by of [DIST, PHARM]) {
        await refused(() => request(by), /^Error: UNAUTHORISED/, by);
    }
});

test('a suspended manufacturer cannot request a recall', async () => {
    await ledger.run(REG, c => org.SuspendOrganisation(c, MAKER));
    await refused(() => request(), /^Error: ORG_NOT_APPROVED/);
});

test('a manufacturer cannot approve its own request', async () => {
    await request();
    await refused(() => approve(MAKER), /^Error: UNAUTHORISED/);
});

test('only the regulator can decide a recall', async () => {
    await request();
    for (const by of [MAKER, DIST, PHARM]) {
        await refused(() => approve(by), /^Error: UNAUTHORISED/, by);
        await refused(() => reject(by), /^Error: UNAUTHORISED/, by);
    }
});

test('recall inputs are validated', async () => {
    await refused(() => request(MAKER, 'short'), /^Error: INVALID_INPUT: recallId/);
    await refused(() => request(MAKER, 'recall-001', 'short'), /^Error: INVALID_INPUT: batchId/);
    await refused(() => request(MAKER, 'recall-001', 'batch-001', 'why'), /^Error: INVALID_INPUT: reasonHash/);
    await refused(() => approve(REG, 'short'), /^Error: INVALID_INPUT: recallId/);
    await refused(() => reject(REG, 'short'), /^Error: INVALID_INPUT: recallId/);
    await request();
    await refused(() => reject(REG, 'recall-001', 'why'), /^Error: INVALID_INPUT: reasonHash/);
});

test('missing batches and recalls are reported', async () => {
    await refused(() => request(MAKER, 'recall-001', 'batch-999'), /^Error: NOT_FOUND/);
    await refused(() => approve(), /^Error: NOT_FOUND/);
    await refused(() => reject(), /^Error: NOT_FOUND/);
});

test('a recall ID cannot be reused', async () => {
    await request();
    await reject();
    await refused(() => request(), /^Error: ALREADY_EXISTS/);
    // A used ID is reported before an unknown batch.
    await refused(() => request(MAKER, 'recall-001', 'batch-999'), /^Error: ALREADY_EXISTS/);
});

test('a second request while one is open is refused', async () => {
    await request();
    for (const by of [MAKER, REG]) {
        await refused(() => request(by, 'recall-002'), /^Error: INVALID_STATE/, by);
    }
});

test('a recalled batch cannot be recalled again', async () => {
    await request();
    await approve();
    await refused(() => request(REG, 'recall-002'), /^Error: INVALID_STATE/);
});

test('a decided recall cannot be decided again', async () => {
    await request();
    await approve();
    await refused(() => approve(), /^Error: INVALID_STATE/);
    // Refusing now would silently lift an active recall.
    await refused(() => reject(), /^Error: INVALID_STATE/);

    await ledger.run(MAKER, c => medicine.RegisterMedicineBatch(c, 'batch-002', HASH, '2028-01-31'));
    await request(MAKER, 'recall-002', 'batch-002');
    await reject(REG, 'recall-002');
    await refused(() => approve(REG, 'recall-002'), /^Error: INVALID_STATE/);
    await refused(() => reject(REG, 'recall-002'), /^Error: INVALID_STATE/);
});

test('a new request is allowed after refusal', async () => {
    await request();
    await reject();
    // Both reasons stay readable.
    deepStrictEqual(await recall(), {
        recallId: 'recall-001', batchId: 'batch-001', requestedBy: MAKER,
        reasonHash: WHY, rejectionReasonHash: WHY_NOT, status: 'REJECTED',
    });
    strictEqual((await batch())?.recallStatus, 'NONE');
    deepStrictEqual(lastEvent(), ['RecallRejected', { recallId: 'recall-001', batchId: 'batch-001' }]);

    await request(MAKER, 'recall-002');
    strictEqual((await batch())?.recallStatus, 'REQUESTED');
});

test('an expired batch can still be recalled', async () => {
    ledger.now = new Date('2030-01-01T00:00:00Z');
    await request();
    await approve();
    strictEqual((await batch())?.recallStatus, 'RECALLED');
});

test('an approved recall blocks acceptance but not rejection', async () => {
    await ship(MAKER, DIST, 'ship-0001');
    await request();
    await approve();
    await refused(() => accept(DIST, 'ship-0001'), /^Error: RECALLED/);
    await ledger.run(DIST, c => shipments.RejectShipment(c, 'ship-0001', HASH));
    strictEqual(lastEvent()[0], 'ShipmentRejected');
    for (const unitId of UNITS) {
        const unit = await ledger.run(REG, c => find<Unit>(c, 'UNIT', unitId));
        strictEqual(unit?.status, 'REGISTERED', unitId);
        strictEqual(unit?.currentShipmentId, '', unitId);
    }
});

test('an approved recall blocks a sale', async () => {
    await stockPharmacy();
    await request();
    await approve();
    await refused(() => sell(), /^Error: RECALLED/);
});

test('a refused recall leaves the pack saleable', async () => {
    await stockPharmacy();
    await request();
    await reject();
    await sell();
    strictEqual(lastEvent()[0], 'UnitSold');
});

test('unit history is unchanged by a recall', async () => {
    // Caught in transit, so both the unit and the shipment are live.
    await ship(MAKER, DIST, 'ship-0001');
    const before = custody();
    // Two units and one shipment: an empty comparison would prove nothing.
    strictEqual(before.size, 3);
    const past = await history();
    await request();
    await reject();
    await request(MAKER, 'recall-002');
    await approve(REG, 'recall-002');
    deepStrictEqual(custody(), before);
    deepStrictEqual(await history(), past);
});

// GetBatch and GetRecall: the full record, for approved organisations of any role.
for (const [name, id, read] of [
    ['batch', 'batch-001', (by: string, id: string) => ledger.run(by, c => medicine.GetBatch(c, id))],
    ['recall', 'recall-001', (by: string, id: string) => ledger.run(by, c => recalls.GetRecall(c, id))],
] as const) {
    test(`an approved organisation of any role can read a ${name}`, async () => {
        await request();
        const stored = name === 'batch' ? await batch() : await recall();
        for (const by of [REG, MAKER, DIST, PHARM]) {
            deepStrictEqual(JSON.parse(await read(by, id)), stored, by);
        }
        await refused(() => read('OtherMSP', id), /^Error: UNAUTHORISED/);
        await refused(() => read(REG, `${name}-999`), /^Error: NOT_FOUND/);
        await refused(() => read(REG, 'short'), /^Error: INVALID_INPUT/);
        await ledger.run(REG, c => org.SuspendOrganisation(c, DIST));
        await refused(() => read(DIST, id), /^Error: ORG_NOT_APPROVED/);
    });
}
