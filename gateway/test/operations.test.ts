import { deepStrictEqual, strictEqual } from 'node:assert';
import { readdirSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { test } from 'node:test';
import { OPERATIONS } from '../src/operations';
import { sign, startGateway, TX_ID } from './support';

// The compiled file is in gateway/build/test.
const CONTRACTS = resolve(__dirname, '../../../chaincode/src');

// Reads the functions out of the contract's source, so the two lists cannot drift apart.
function contractFunctions() {
    const found: typeof OPERATIONS = {};
    for (const file of readdirSync(CONTRACTS).filter(name => name.endsWith('.ts'))) {
        const source = readFileSync(join(CONTRACTS, file), 'utf8');
        const contract = /^export class (\w+) extends Contract\b/m.exec(source)?.[1];
        const methods = [...source.matchAll(
            /^\s*@Transaction\((true|false)?\)\s+(?:@Returns\('\w+'\)\s+)?async (\w+)\(ctx: Context([^)]*)\)/gm)];
        // Every decorator must have been understood, or a function could be missed.
        strictEqual(methods.length, source.match(/^\s*@Transaction\(/gm)?.length ?? 0, file);
        for (const [, submits, name, parameters] of methods) {
            found[name] = {
                contract: contract!,
                args: parameters.split(',').slice(1).map(p => p.split(':')[0].trim()),
                kind: submits === 'false' ? 'evaluate' : 'submit',
            };
        }
    }
    return found;
}

const gateway = startGateway();
const HASH = 'a'.repeat(64);
const batch = { batchId: 'batch-0001', dataHash: HASH, expiryDate: '2030-12-31' };

test("exposes exactly the contract's functions", () => {
    deepStrictEqual(OPERATIONS, contractFunctions());
});

test('passes arguments in contract order whatever the JSON order', async () => {
    const { post, calls } = await gateway;
    calls.length = 0;
    const { expiryDate, batchId, dataHash } = batch;
    const response = await post('RegisterMedicineBatch', { expiryDate, dataHash, batchId }, await sign());
    deepStrictEqual(response.body, { result: null, txId: TX_ID });
    deepStrictEqual(calls, [{ contract: 'MedicineContract', kind: 'submit', name: 'RegisterMedicineBatch',
        args: [batchId, dataHash, expiryDate] }]);
});

test('returns the parsed result of a read, with no transaction ID', async () => {
    const { post } = await gateway;
    const response = await post('GetBatch', { batchId: batch.batchId }, await sign());
    strictEqual(response.status, 200);
    deepStrictEqual(response.body, { result: { ok: true }, txId: null });
});

test('refuses missing, extra and non-string arguments', async () => {
    const { post, calls } = await gateway;
    calls.length = 0;
    const token = await sign();
    const bad: unknown[] = [
        {}, { batchId: batch.batchId, dataHash: HASH }, { ...batch, extra: 'x' },
        { batchId: batch.batchId, dataHash: HASH, expiry: '2030-12-31' },
        { ...batch, batchId: 12345678 }, { ...batch, batchId: null }, { ...batch, batchId: ['batch-0001'] },
        { ...batch, dataHash: { hash: HASH } },
        [batch.batchId, HASH, '2030-12-31'], 'not json', '"text"', '',
    ];
    for (const body of bad) {
        const response = await post('RegisterMedicineBatch', body, token);
        strictEqual(response.status, 400, JSON.stringify(body));
        strictEqual(response.body.code, 'INVALID_INPUT');
    }
    strictEqual(calls.length, 0);
});

test('refuses a body that is not sent as JSON', async () => {
    const { url, calls } = await gateway;
    calls.length = 0;
    const response = await fetch(`${url}/operations/RegisterMedicineBatch`, {
        method: 'POST',
        headers: { 'content-type': 'text/plain', authorization: `Bearer ${await sign()}` },
        body: JSON.stringify(batch),
    });
    strictEqual(response.status, 400);
    strictEqual((await response.json() as { code: string }).code, 'INVALID_INPUT');
    strictEqual(calls.length, 0);
});

test('refuses a body over 100 kB', async () => {
    const { post, calls } = await gateway;
    calls.length = 0;
    const response = await post('RegisterMedicineBatch', { ...batch, dataHash: 'a'.repeat(101 * 1024) }, await sign());
    strictEqual(response.status, 400);
    strictEqual(response.body.code, 'INVALID_INPUT');
    strictEqual(calls.length, 0);
});

test('accepts an array for unitsJson and unitIdsJson and sends it as JSON text', async () => {
    const { post, calls } = await gateway;
    calls.length = 0;
    const token = await sign();
    const units = [{ unitId: 'unit-0001', dataHash: HASH }];
    await post('RegisterMedicineUnits', { batchId: batch.batchId, unitsJson: units }, token);
    await post('TransferMedicine', { shipmentId: 'ship-0001', toMsp: 'DistributorMSP', unitIdsJson: ['unit-0001'] }, token);
    deepStrictEqual(calls.map(call => call.args), [
        [batch.batchId, JSON.stringify(units)],
        ['ship-0001', 'DistributorMSP', '["unit-0001"]'],
    ]);
});

test('knows no operation outside the table', async () => {
    const { post, calls } = await gateway;
    calls.length = 0;
    const token = await sign();
    for (const name of ['DeleteEverything', 'constructor', '__proto__', 'toString', 'getBatch']) {
        const response = await post(name, {}, token);
        strictEqual(response.status, 404, name);
        strictEqual(response.body.code, 'UNKNOWN_OPERATION');
    }
    strictEqual(calls.length, 0);
});
