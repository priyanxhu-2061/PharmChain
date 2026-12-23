// The contracts on real Fabric. IDs are random, so the tests can repeat on a kept ledger.
import { deepStrictEqual, ok, rejects, strictEqual } from 'node:assert';
import { randomBytes, randomUUID } from 'node:crypto';
import { after, before, test } from 'node:test';
import { CommitError, GatewayError, StatusCode } from '@hyperledger/fabric-gateway';
import { connect } from '../src/connect';

type Client = Awaited<ReturnType<typeof connect>>;
let regulator: Client, manufacturer: Client, distributor: Client, pharmacy: Client;

before(async () => {
    [regulator, manufacturer, distributor, pharmacy] = await Promise.all(
        ['regulator', 'manufacturer', 'distributor', 'pharmacy'].map(connect));
});
after(() => {
    for (const client of [regulator, manufacturer, distributor, pharmacy]) {
        client?.close();
    }
});

const newId = (prefix: string) => `${prefix}-${randomUUID()}`;
const newHash = () => randomBytes(32).toString('hex');
const EXPIRY = `${new Date().getUTCFullYear() + 2}-12-31`;

const submit = (client: Client, contract: string, name: string, ...args: string[]) =>
    client.contract(contract).submitTransaction(name, ...args);
const evaluate = async (client: Client, contract: string, name: string, ...args: string[]) =>
    JSON.parse(Buffer.from(await client.contract(contract).evaluateTransaction(name, ...args)).toString());

// The contract's coded message arrives in the details the peers send back.
const messages = (error: unknown) => error instanceof GatewayError
    ? [error.message, ...error.details.map(d => d.message)].join('\n')
    : String(error);
const refusedWith = (action: Promise<unknown>, code: string) => rejects(action, error => {
    ok(messages(error).includes(`${code}: `), `expected ${code}, got: ${messages(error)}`);
    return true;
});

async function registerPack() {
    const batchId = newId('batch');
    const unitId = newId('unit');
    await submit(manufacturer, 'MedicineContract', 'RegisterMedicineBatch', batchId, newHash(), EXPIRY);
    await submit(manufacturer, 'MedicineContract', 'RegisterMedicineUnits',
        batchId, JSON.stringify([{ unitId, dataHash: newHash() }]));
    return { batchId, unitId };
}

async function send(from: Client, toMsp: string, unitId: string) {
    const shipmentId = newId('ship');
    await submit(from, 'ShipmentContract', 'TransferMedicine', shipmentId, toMsp, JSON.stringify([unitId]));
    return shipmentId;
}

async function ship(from: Client, to: Client, toMsp: string, unitId: string) {
    const shipmentId = await send(from, toMsp, unitId);
    await submit(to, 'ShipmentContract', 'AcceptShipment', shipmentId);
}

async function packAtPharmacy() {
    const pack = await registerPack();
    await ship(manufacturer, distributor, 'DistributorMSP', pack.unitId);
    await ship(distributor, pharmacy, 'PharmacyMSP', pack.unitId);
    return pack;
}

test('one pack goes from registration to redemption', async () => {
    const { unitId } = await packAtPharmacy();
    await submit(pharmacy, 'VerificationContract', 'RecordSale', unitId);
    await submit(regulator, 'VerificationContract', 'RedeemUnit', unitId);

    const unit = await evaluate(pharmacy, 'VerificationContract', 'VerifyMedicine', unitId);
    strictEqual(unit.status, 'REDEEMED');
    const history: { unit: { status: string } }[] =
        await evaluate(regulator, 'VerificationContract', 'GetMedicineHistory', unitId);
    // The exact order also proves the contract's assumption about the ledger's history order.
    deepStrictEqual(history.map(entry => entry.unit.status),
        ['REGISTERED', 'IN_TRANSIT', 'AT_DISTRIBUTOR', 'IN_TRANSIT', 'AT_PHARMACY', 'SOLD', 'REDEEMED']);
});

test('a real distributor certificate cannot register a batch', async () => {
    const batchId = newId('batch');
    const hash = newHash();
    await refusedWith(submit(distributor, 'MedicineContract', 'RegisterMedicineBatch', batchId, hash, EXPIRY), 'UNAUTHORISED');
    // Nothing was written: the ID is still free for its rightful user.
    await submit(manufacturer, 'MedicineContract', 'RegisterMedicineBatch', batchId, hash, EXPIRY);
});

test('a real pharmacy certificate cannot sell a pack it does not own', async () => {
    const { unitId } = await registerPack();
    await refusedWith(submit(pharmacy, 'VerificationContract', 'RecordSale', unitId), 'NOT_OWNER');
});

test('ten simultaneous redemptions: exactly one commits', async () => {
    const { unitId } = await packAtPharmacy();
    await submit(pharmacy, 'VerificationContract', 'RecordSale', unitId);

    const results = await Promise.allSettled(Array.from({ length: 10 },
        () => submit(regulator, 'VerificationContract', 'RedeemUnit', unitId)));

    const losers = results.filter(r => r.status === 'rejected').map(r => r.reason as unknown);
    strictEqual(results.length - losers.length, 1, 'exactly one commit');
    const reasons = losers.map(error => {
        if (error instanceof CommitError && error.code === StatusCode.MVCC_READ_CONFLICT) {
            return 'MVCC_READ_CONFLICT';
        }
        ok(messages(error).includes('ALREADY_REDEEMED: '), `unexpected failure: ${messages(error)}`);
        return 'ALREADY_REDEEMED';
    });
    console.log('losers:', reasons.join(', '));
    const unit = await evaluate(regulator, 'VerificationContract', 'VerifyMedicine', unitId);
    strictEqual(unit.status, 'REDEEMED');
});

test('a recalled batch cannot be sold', async () => {
    const { batchId, unitId } = await packAtPharmacy();
    const recallId = newId('recall');
    await submit(manufacturer, 'RecallContract', 'RequestRecall', recallId, batchId, newHash());
    await submit(regulator, 'RecallContract', 'ApproveRecall', recallId);
    await refusedWith(submit(pharmacy, 'VerificationContract', 'RecordSale', unitId), 'RECALLED');
});

const statusOf = async (unitId: string) =>
    (await evaluate(regulator, 'VerificationContract', 'VerifyMedicine', unitId)).status as string;

test('a pack recalled in transit cannot be accepted, but can be sent back', async () => {
    const { batchId, unitId } = await registerPack();
    const shipmentId = await send(manufacturer, 'DistributorMSP', unitId);
    const recallId = newId('recall');
    await submit(manufacturer, 'RecallContract', 'RequestRecall', recallId, batchId, newHash());
    await submit(regulator, 'RecallContract', 'ApproveRecall', recallId);
    await refusedWith(submit(distributor, 'ShipmentContract', 'AcceptShipment', shipmentId), 'RECALLED');
    await submit(distributor, 'ShipmentContract', 'RejectShipment', shipmentId, newHash());
    strictEqual(await statusOf(unitId), 'REGISTERED');
});

test('only the sender can cancel a shipment, and the pack can then be shipped again', async () => {
    const { unitId } = await registerPack();
    const shipmentId = await send(manufacturer, 'DistributorMSP', unitId);
    await refusedWith(submit(distributor, 'ShipmentContract', 'CancelShipment', shipmentId, newHash()), 'UNAUTHORISED');
    await submit(manufacturer, 'ShipmentContract', 'CancelShipment', shipmentId, newHash());
    strictEqual(await statusOf(unitId), 'REGISTERED');
    strictEqual((await evaluate(distributor, 'ShipmentContract', 'GetShipment', shipmentId)).status, 'CANCELLED');
    await ship(manufacturer, distributor, 'DistributorMSP', unitId);
    strictEqual(await statusOf(unitId), 'AT_DISTRIBUTOR');
});
