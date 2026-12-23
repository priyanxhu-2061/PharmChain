import { deepStrictEqual, rejects, strictEqual } from 'node:assert';
import { beforeEach, test } from 'node:test';
import type { Context } from 'fabric-contract-api';
import Long from 'long';
import { contracts } from '../src';
import { MedicineContract } from '../src/medicine';
import type { Batch, Unit } from '../src/model';
import { OrganisationContract } from '../src/organisation';
import { ShipmentContract } from '../src/shipment';
import { find, save } from '../src/support';
import { VerificationContract } from '../src/verification';
import { FakeLedger } from './fake';

const org = new OrganisationContract();
const medicine = new MedicineContract();
const shipments = new ShipmentContract();
const verification = new VerificationContract();
const HASH = 'a'.repeat(64);
const REG = 'RegulatorMSP';
const MAKER = 'ManufacturerMSP';
const DIST = 'DistributorMSP';
const PHARM = 'PharmacyMSP';
let ledger: FakeLedger;

// Both units start on the pharmacy's shelf.
beforeEach(async () => {
    ledger = new FakeLedger();
    await ledger.run(REG, c => org.InitLedger(c, ''));
    for (const [mspId, role] of [[MAKER, 'MANUFACTURER'], [DIST, 'DISTRIBUTOR'], [PHARM, 'PHARMACY']]) {
        await ledger.run(mspId, c => org.RegisterOrganisation(c, role, ''));
        await ledger.run(REG, c => org.ApproveOrganisation(c, mspId));
    }
    await ledger.run(MAKER, c => medicine.RegisterMedicineBatch(c, 'batch-001', HASH, '2028-01-31'));
    const ids = ['unit-0001', 'unit-0002'];
    await ledger.run(MAKER, c => medicine.RegisterMedicineUnits(
        c, 'batch-001', JSON.stringify(ids.map(unitId => ({ unitId, dataHash: HASH })))));
    for (const [from, to, shipmentId] of [[MAKER, DIST, 'ship-0001'], [DIST, PHARM, 'ship-0002']]) {
        await ledger.run(from, c => shipments.TransferMedicine(c, shipmentId, to, JSON.stringify(ids)));
        await ledger.run(to, c => shipments.AcceptShipment(c, shipmentId));
    }
});

const sell = (unitId = 'unit-0001', by = PHARM) => ledger.run(by, c => verification.RecordSale(c, unitId));
const redeem = (unitId = 'unit-0001', by = REG) => ledger.run(by, c => verification.RedeemUnit(c, unitId));
const verify = async (unitId = 'unit-0001', by = PHARM) =>
    JSON.parse(await ledger.run(by, c => verification.VerifyMedicine(c, unitId)));
const history = async (unitId = 'unit-0001', by = REG) =>
    JSON.parse(await ledger.run(by, c => verification.GetMedicineHistory(c, unitId)));
const unit = (id = 'unit-0001') => ledger.run(REG, c => find<Unit>(c, 'UNIT', id));
const setUnit = async (changes: Partial<Unit>) => {
    const stored = await unit();
    await ledger.run(REG, c => save(c, 'UNIT', 'unit-0001', { ...stored, ...changes }));
};
const setRecall = async (recallStatus: Batch['recallStatus']) => {
    const stored = await ledger.run(REG, c => find<Batch>(c, 'BATCH', 'batch-001'));
    await ledger.run(REG, c => save(c, 'BATCH', 'batch-001', { ...stored, recallStatus }));
};
const lastEvent = () => {
    const event = ledger.events.at(-1);
    return [event?.name, JSON.parse(String(event?.payload))];
};
// A refused transaction must leave the ledger and its events untouched.
const refused = async (action: () => Promise<unknown>, error: RegExp, message?: string) => {
    const state = new Map(ledger.state);
    const events = ledger.events.length;
    await rejects(action(), error, message);
    deepStrictEqual(ledger.state, state);
    strictEqual(ledger.events.length, events);
};

test('the verification contract is deployed', () => {
    strictEqual(contracts.includes(VerificationContract), true);
});

test('a pharmacy sells once', async () => {
    const before = await unit();
    await sell();
    deepStrictEqual(await unit(), { ...before, status: 'SOLD' });
    deepStrictEqual(lastEvent(), ['UnitSold', { unitId: 'unit-0001', batchId: 'batch-001' }]);
    await refused(() => sell(), /^Error: ALREADY_SOLD/);
});

test('a distributor cannot record a sale', async () => {
    for (const by of [DIST, MAKER, REG]) {
        await refused(() => sell('unit-0001', by), /^Error: UNAUTHORISED/, by);
    }
});

test('a suspended pharmacy cannot record a sale', async () => {
    await ledger.run(REG, c => org.SuspendOrganisation(c, PHARM));
    await refused(() => sell(), /^Error: ORG_NOT_APPROVED/);
});

test('a pharmacy can only sell a unit it owns and holds', async () => {
    await refused(() => sell('unit-9999'), /^Error: NOT_FOUND/);
    await setUnit({ ownerMsp: DIST, status: 'IN_TRANSIT' });
    await refused(() => sell(), /^Error: NOT_OWNER/);
    for (const status of ['REGISTERED', 'IN_TRANSIT', 'AT_DISTRIBUTOR'] as const) {
        await setUnit({ ownerMsp: PHARM, status });
        await refused(() => sell(), /^Error: INVALID_STATE/, status);
    }
});

test('a pack can be sold on its expiry date, not after', async () => {
    ledger.now = new Date('2028-01-31T23:59:59Z');
    await sell('unit-0001');
    ledger.now = new Date('2028-02-01T00:00:00Z');
    await refused(() => sell('unit-0002'), /^Error: EXPIRED/);
});

test('a recalled pack cannot be sold', async () => {
    await setRecall('RECALLED');
    // Recall is reported before expiry.
    ledger.now = new Date('2028-02-01T00:00:00Z');
    await refused(() => sell(), /^Error: RECALLED/);
});

test('a recall that is only requested does not block a sale', async () => {
    await setRecall('REQUESTED');
    await sell();
    strictEqual((await unit())?.status, 'SOLD');
});

test('a sold or redeemed pack reports that first, even if recalled and expired', async () => {
    await sell();
    await setRecall('RECALLED');
    ledger.now = new Date('2028-02-01T00:00:00Z');
    await refused(() => sell(), /^Error: ALREADY_SOLD/);
    await setUnit({ status: 'REDEEMED' });
    await refused(() => sell(), /^Error: ALREADY_SOLD/);
    await refused(() => redeem(), /^Error: ALREADY_REDEEMED/);
});

test('the regulator redeems a sold pack once', async () => {
    await sell();
    const sold = await unit();
    await redeem();
    deepStrictEqual(await unit(), { ...sold, status: 'REDEEMED' });
    deepStrictEqual(lastEvent(), ['UnitRedeemed', { unitId: 'unit-0001', batchId: 'batch-001' }]);
    await refused(() => redeem(), /^Error: ALREADY_REDEEMED/);
    await refused(() => sell(), /^Error: ALREADY_SOLD/);
});

test('an unsold pack cannot be redeemed', async () => {
    await refused(() => redeem(), /^Error: NOT_SOLD/);
    await refused(() => redeem('unit-9999'), /^Error: NOT_FOUND/);
    await setRecall('RECALLED');
    await refused(() => redeem(), /^Error: NOT_SOLD/);
});

test('a pharmacy cannot redeem', async () => {
    await sell();
    for (const by of [PHARM, MAKER, DIST]) {
        await refused(() => redeem('unit-0001', by), /^Error: UNAUTHORISED/, by);
    }
});

test('a recalled pack cannot be redeemed', async () => {
    await sell();
    await setRecall('RECALLED');
    await refused(() => redeem(), /^Error: RECALLED/);
});

test('an expired pack that was sold can still be redeemed', async () => {
    await sell();
    ledger.now = new Date('2028-02-01T00:00:00Z');
    await redeem();
    strictEqual((await unit())?.status, 'REDEEMED');
});

test('verify returns state, hash, expiry and recall', async () => {
    await setRecall('REQUESTED');
    const expected = {
        unitId: 'unit-0001', batchId: 'batch-001', status: 'AT_PHARMACY', dataHash: HASH,
        expiryDate: '2028-01-31', recallStatus: 'REQUESTED', manufacturerMsp: MAKER,
    };
    deepStrictEqual(await verify(), expected);
    // Any channel member may verify, even one with no organisation record.
    deepStrictEqual(await verify('unit-0001', 'OtherMSP'), expected);
});

test('verify of an unknown unit fails', async () => {
    await refused(() => verify('unit-9999'), /^Error: NOT_FOUND/);
});

test('history lists every state, oldest first', async () => {
    await sell();
    await redeem();
    const entries = await history();
    deepStrictEqual(entries.map((e: { unit: Unit }) => e.unit.status),
        ['REGISTERED', 'IN_TRANSIT', 'AT_DISTRIBUTOR', 'IN_TRANSIT', 'AT_PHARMACY', 'SOLD', 'REDEEMED']);
    deepStrictEqual(entries.at(-1).unit, await unit());
    strictEqual(new Set(entries.map((e: { txId: string }) => e.txId)).size, 7);
    for (const { timestamp } of entries) {
        strictEqual(new Date(timestamp).toISOString(), timestamp);
    }
});

// Clients choose transaction timestamps, so they must not decide the order.
test('history keeps commit order when a later transaction claims an earlier time', async () => {
    ledger.now = new Date('2026-05-01T12:30:00.250Z');
    await sell();
    const entries = await history();
    strictEqual(entries.at(-1).unit.status, 'SOLD');
    strictEqual(entries.at(-1).timestamp, '2026-05-01T12:30:00.250Z');
    strictEqual(entries[0].unit.status, 'REGISTERED');
});

// The library's types say seconds is a Long, although history gives a plain number.
test('history also accepts Long seconds', async () => {
    const entries = await ledger.run(REG, c => {
        const value = Buffer.from(JSON.stringify({}));
        const stub = {
            createCompositeKey: c.stub.createCompositeKey,
            getState: c.stub.getState,
            getHistoryForKey: () => (async function* () {
                yield { txId: 'tx', value, isDelete: false, timestamp: { seconds: Long.fromNumber(60), nanos: 0 } };
            })(),
        };
        return verification.GetMedicineHistory({ stub, clientIdentity: c.clientIdentity } as unknown as Context, 'unit-0001');
    });
    strictEqual(JSON.parse(entries)[0].timestamp, '1970-01-01T00:01:00.000Z');
});

test('any approved organisation can read history, others cannot', async () => {
    for (const by of [REG, MAKER, DIST, PHARM]) {
        strictEqual((await history('unit-0001', by)).length, 5, by);
    }
    await refused(() => history('unit-0001', 'OtherMSP'), /^Error: UNAUTHORISED/);
    await ledger.run(REG, c => org.SuspendOrganisation(c, DIST));
    await refused(() => history('unit-0001', DIST), /^Error: ORG_NOT_APPROVED/);
});

test('history of an unknown unit fails', async () => {
    await refused(() => history('unit-9999'), /^Error: NOT_FOUND/);
});

test('bad unit IDs are refused', async () => {
    for (const action of [() => sell('short'), () => redeem('short'), () => verify('short'), () => history('short')]) {
        await refused(action, /^Error: INVALID_INPUT/);
    }
});
