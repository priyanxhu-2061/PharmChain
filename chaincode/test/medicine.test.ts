import { deepStrictEqual, rejects, strictEqual } from 'node:assert';
import { beforeEach, test } from 'node:test';
import { MedicineContract } from '../src/medicine';
import type { Batch, Unit } from '../src/model';
import { OrganisationContract } from '../src/organisation';
import { find, save } from '../src/support';
import { FakeLedger } from './fake';
import { ledgerHelpers } from './helpers';

const org = new OrganisationContract();
const medicine = new MedicineContract();
const HASH = 'a'.repeat(64);
let ledger: FakeLedger;
const { lastEvent, refused } = ledgerHelpers(() => ledger);

beforeEach(async () => {
    ledger = new FakeLedger();
    await ledger.run('RegulatorMSP', c => org.InitLedger(c, ''));
    for (const [mspId, role] of [['ManufacturerMSP', 'MANUFACTURER'], ['PharmacyMSP', 'PHARMACY']]) {
        await ledger.run(mspId, c => org.RegisterOrganisation(c, role, ''));
        await ledger.run('RegulatorMSP', c => org.ApproveOrganisation(c, mspId));
    }
});

const addBatch = (batchId = 'batch-001', expiry = '2028-01-31', by = 'ManufacturerMSP') =>
    ledger.run(by, c => medicine.RegisterMedicineBatch(c, batchId, HASH, expiry));
const addJson = (json: string, batchId = 'batch-001', by = 'ManufacturerMSP') =>
    ledger.run(by, c => medicine.RegisterMedicineUnits(c, batchId, json));
const units = (...ids: string[]) => JSON.stringify(ids.map(unitId => ({ unitId, dataHash: HASH })));
const addUnits = (...ids: string[]) => addJson(units(...ids));
const many = (count: number) => Array.from({ length: count }, (_, i) => `unit-${1000 + i}`);
const unit = (id: string) => ledger.run('RegulatorMSP', c => find<Unit>(c, 'UNIT', id));
const batch = (id: string) => ledger.run('RegulatorMSP', c => find<Batch>(c, 'BATCH', id));
const setBatch = async (changes: Partial<Batch>) => {
    const stored = await batch('batch-001');
    await ledger.run('RegulatorMSP', c => save(c, 'BATCH', 'batch-001', { ...stored, ...changes }));
};

test('a manufacturer registers a batch and units', async () => {
    await addBatch();
    deepStrictEqual(await batch('batch-001'), {
        batchId: 'batch-001', manufacturerMsp: 'ManufacturerMSP', dataHash: HASH,
        expiryDate: '2028-01-31', recallStatus: 'NONE',
    });
    deepStrictEqual(lastEvent(), ['BatchRegistered', { batchId: 'batch-001' }]);

    await addUnits('unit-0001', 'unit-0002');
    for (const unitId of ['unit-0001', 'unit-0002']) {
        deepStrictEqual(await unit(unitId), {
            unitId, batchId: 'batch-001', ownerMsp: 'ManufacturerMSP', status: 'REGISTERED',
            dataHash: HASH, currentShipmentId: '',
        });
    }
    deepStrictEqual(lastEvent(), ['UnitsRegistered', { batchId: 'batch-001', count: 2 }]);
});

test('a pharmacy cannot register a batch', async () => {
    await rejects(addBatch('batch-001', '2028-01-31', 'PharmacyMSP'), /^Error: UNAUTHORISED/);
    await addBatch();
    await rejects(addJson(units('unit-0001'), 'batch-001', 'PharmacyMSP'), /^Error: UNAUTHORISED/);
});

test('only the batch manufacturer can add units', async () => {
    await addBatch();
    await setBatch({ manufacturerMsp: 'OtherMakerMSP' });
    await rejects(addUnits('unit-0001'), /^Error: UNAUTHORISED/);
});

test('a suspended manufacturer cannot register', async () => {
    await addBatch();
    await ledger.run('RegulatorMSP', c => org.SuspendOrganisation(c, 'ManufacturerMSP'));
    await rejects(addBatch('batch-002'), /^Error: ORG_NOT_APPROVED/);
    await rejects(addUnits('unit-0001'), /^Error: ORG_NOT_APPROVED/);
});

test('an existing batch or unit ID is refused', async () => {
    await addBatch();
    await rejects(addBatch(), /^Error: ALREADY_EXISTS/);
    await addUnits('unit-0001');
    await rejects(addUnits('unit-0001'), /^Error: ALREADY_EXISTS/);
});

test('the same unit twice in one request is refused', async () => {
    await addBatch();
    await rejects(addUnits('unit-0001', 'unit-0001'), /^Error: INVALID_INPUT/);
});

test('units need an existing batch', async () => {
    await rejects(addUnits('unit-0001'), /^Error: NOT_FOUND/);
});

test('bad IDs, hashes and unit lists are refused', async () => {
    await rejects(addBatch('short'), /^Error: INVALID_INPUT/);
    await rejects(ledger.run('ManufacturerMSP', c => medicine.RegisterMedicineBatch(c, 'batch-001', 'abc', '2028-01-31')),
        /^Error: INVALID_INPUT/);
    await addBatch();
    await rejects(addJson(units('unit-0001'), 'short'), /^Error: INVALID_INPUT/);
    const good = { unitId: 'unit-0001', dataHash: HASH };
    const bad = [
        'not json', '{}', '"unit-0001"', '[]', '[null]', '[1]', '["unit-0001"]', '[[]]', '[{}]',
        ...[
            { unitId: 'unit-0001' },
            { dataHash: HASH },
            { ...good, ownerMsp: 'PharmacyMSP' },
            { ...good, unitId: 12345678 },
            { ...good, unitId: ['unit-0001'] },
            { ...good, dataHash: null },
            { ...good, unitId: 'short' },
            { ...good, dataHash: 'abc' },
        ].map(entry => JSON.stringify([entry])),
    ];
    for (const json of bad) {
        await rejects(addJson(json), /^Error: INVALID_INPUT/, json);
    }
});

test('an expiry date in the past is refused', async () => {
    // The fake ledger's clock reads 2027-01-15.
    await rejects(addBatch('batch-001', '2027-01-14'), /^Error: INVALID_EXPIRY/);
    await rejects(addBatch('batch-001', '2027-01-15'), /^Error: INVALID_EXPIRY/);
    await addBatch('batch-001', '2027-01-16');
});

test('2027-02-30 is refused', async () => {
    await rejects(addBatch('batch-001', '2027-02-30'), /^Error: INVALID_INPUT/);
});

test('100 units pass and 101 fail', async () => {
    await addBatch();
    await rejects(addUnits(...many(101)), /^Error: GROUP_TOO_LARGE/);
    await addUnits(...many(100));
    strictEqual((await unit('unit-1099'))?.status, 'REGISTERED');
    deepStrictEqual(lastEvent(), ['UnitsRegistered', { batchId: 'batch-001', count: 100 }]);
});

test('units cannot be added to a recalled batch', async () => {
    await addBatch();
    // A recall that is only requested does not stop registration.
    await setBatch({ recallStatus: 'REQUESTED' });
    await addUnits('unit-0001');
    await setBatch({ recallStatus: 'RECALLED' });
    await rejects(addUnits('unit-0002'), /^Error: RECALLED/);
});

test('one bad unit registers none of the group', async () => {
    await addBatch();
    const events = ledger.events.length;
    await rejects(addUnits('unit-0001', 'unit-0002', 'bad'), /^Error: INVALID_INPUT/);
    strictEqual(await unit('unit-0001'), undefined);
    strictEqual(await unit('unit-0002'), undefined);
    strictEqual(ledger.events.length, events);
});

test('units cannot be added after the batch has expired', async () => {
    await addBatch();
    // The expiry date itself is still allowed, as for sales.
    ledger.now = new Date('2028-01-31T23:59:59Z');
    await addUnits('unit-0001');
    ledger.now = new Date('2028-02-01T00:00:00Z');
    await refused(() => addUnits('unit-0002'), /^Error: EXPIRED/);
});

test('an existing unit means the new one beside it is not registered', async () => {
    await addBatch();
    await addUnits('unit-0001');
    await refused(() => addUnits('unit-0002', 'unit-0001'), /^Error: ALREADY_EXISTS/);
    strictEqual(await unit('unit-0002'), undefined);
});
