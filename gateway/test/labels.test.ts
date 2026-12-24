import { deepStrictEqual, strictEqual, throws } from 'node:assert';
import { generateKeyPairSync, webcrypto } from 'node:crypto';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { test } from 'node:test';
import type { ServiceError } from '@grpc/grpc-js';
import { GatewayError } from '@hyperledger/fabric-gateway';
import { labelPayload, loadLabelKey } from '../src/labels';
import { MSP_ID, newKeys, sign, startGateway } from './support';

const labelKeys = newKeys();
const spki = (key = labelKeys.publicKey) => key.export({ type: 'spki', format: 'pem' }).toString();

// A ledger that records "labelPublicKey" for the organisation.
const holds = (labelPublicKey: string) => ({
    evaluate: async () => Buffer.from(JSON.stringify({ mspId: MSP_ID, labelPublicKey })),
});
const withKey = (ledgerKey = spki(), key: typeof labelKeys.privateKey | undefined = labelKeys.privateKey) =>
    startGateway(holds(ledgerKey), MSP_ID, undefined, key);

const label = { unitId: 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', medicineCode: 'PCM500', batchNo: 'B-1', expiryDate: '2028-01-31' };
const body = { labels: [label] };

// As a browser will check it.
async function verifies(publicPem: string, payload: Uint8Array, signature: Uint8Array) {
    const der = Buffer.from(publicPem.replace(/-----[^-]+-----|\s/g, ''), 'base64');
    const algorithm = { name: 'ECDSA', namedCurve: 'P-256' };
    const key = await webcrypto.subtle.importKey('spki', der, algorithm, false, ['verify']);
    return webcrypto.subtle.verify({ name: 'ECDSA', hash: 'SHA-256' }, key, signature, payload);
}

const parts = (signed: string) => signed.split('.').map(part => Buffer.from(part, 'base64url'));

async function call(gateway: Awaited<ReturnType<typeof startGateway>>, path: 'key' | 'sign',
    sent?: unknown, claims: Record<string, unknown> = {}, token?: string) {
    const response = await fetch(`${gateway.url}/labels/${path}`, {
        method: path === 'sign' ? 'POST' : 'GET',
        headers: {
            'content-type': 'application/json',
            authorization: `Bearer ${token ?? await sign(claims)}`,
        },
        body: path === 'sign' ? JSON.stringify(sent) : undefined,
    });
    const text = await response.text();
    return { status: response.status, body: JSON.parse(text) };
}

test('signs a canonical payload with exactly six keys, in the order of the labels', async () => {
    const gateway = await withKey();
    const second = { ...label, unitId: 'B'.repeat(26), batchNo: 'बैच-७' };
    const response = await call(gateway, 'sign', { labels: [label, second] });
    strictEqual(response.status, 200);
    strictEqual(response.body.signed.length, 2);
    const [payload, signature] = parts(response.body.signed[0]);
    strictEqual(payload.toString(),
        `{"b":"B-1","e":"2028-01-31","m":"PCM500","o":"${MSP_ID}","u":"${label.unitId}","v":1}`);
    strictEqual(signature.length, 64);
    strictEqual(await verifies(spki(), payload, signature), true);
    const [otherPayload, otherSignature] = parts(response.body.signed[1]);
    strictEqual(JSON.parse(otherPayload.toString()).u, second.unitId);
    strictEqual(JSON.parse(otherPayload.toString()).b, 'बैच-७');
    strictEqual(await verifies(spki(), otherPayload, otherSignature), true);
    // One changed byte.
    payload[6] ^= 1;
    strictEqual(await verifies(spki(), payload, signature), false);
    // base64url has no padding.
    strictEqual(/^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(response.body.signed[0]), true);
});

test('normalises the strings to NFC', () => {
    const decomposed = labelPayload(MSP_ID, { ...label, batchNo: 'Cafe\u0301' });
    strictEqual(JSON.parse(decomposed).b, 'Caf\u00e9');
});

test('gives the public key, without asking the ledger', async () => {
    const gateway = await withKey();
    const response = await call(gateway, 'key');
    deepStrictEqual(response, { status: 200, body: { publicKey: spki() } });
    strictEqual(gateway.calls.length, 0);
});

test('compares the key with the ledger only until it has matched', async () => {
    // Other line endings, the same key.
    const gateway = await withKey(spki().replaceAll('\n', '\r\n'));
    for (let tries = 0; tries < 2; tries++) {
        strictEqual((await call(gateway, 'sign', body)).status, 200);
    }
    deepStrictEqual(gateway.calls, [{ contract: 'OrganisationContract', kind: 'evaluate',
        name: 'GetOrganisation', args: [MSP_ID] }]);
});

test('signs nothing when the ledger holds another key, none or no PEM', async () => {
    const other = spki(newKeys().publicKey);
    for (const ledgerKey of [other, '', '-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----\n']) {
        const gateway = await withKey(ledgerKey);
        for (let tries = 0; tries < 2; tries++) {
            const response = await call(gateway, 'sign', body);
            strictEqual(response.status, 409);
            strictEqual(response.body.code, 'LABEL_KEY_MISMATCH');
            strictEqual(response.body.signed, undefined);
        }
        // Asked again each time, so that a key recorded later counts.
        strictEqual(gateway.calls.length, 2);
    }
});

test('signs nothing when the organisation is not on the ledger', async () => {
    const message = `chaincode response 500, NOT_FOUND: no ORG with ID ${MSP_ID}`;
    const missing = new GatewayError({
        code: 10, message, details: [{ address: 'peer', mspId: MSP_ID, message }],
        cause: new Error(message) as ServiceError,
    });
    const gateway = await startGateway({ evaluate: async () => { throw missing; } }, MSP_ID, undefined, labelKeys.privateKey);
    const response = await call(gateway, 'sign', body);
    deepStrictEqual(response, { status: 404, body: { code: 'NOT_FOUND', message: `no ORG with ID ${MSP_ID}` } });
});

test('signs nothing when the ledger cannot be asked', async () => {
    const gateway = await startGateway({}, MSP_ID, async () => { throw new Error('down'); }, labelKeys.privateKey);
    const response = await call(gateway, 'sign', body);
    strictEqual(response.status, 503);
    strictEqual(response.body.code, 'LEDGER_UNAVAILABLE');
});

test('has no key without a key file', async () => {
    const gateway = await startGateway();
    for (const path of ['key', 'sign'] as const) {
        const response = await call(gateway, path, body);
        strictEqual(response.status, 409);
        strictEqual(response.body.code, 'NO_LABEL_KEY');
    }
    strictEqual(gateway.calls.length, 0);
});

test('is for a manufacturer, with a gateway token of this organisation', async () => {
    const gateway = await withKey();
    for (const path of ['key', 'sign'] as const) {
        const role = await call(gateway, path, body, { role: 'PHARMACY' });
        deepStrictEqual([role.status, role.body.code], [403, 'ROLE_NOT_ALLOWED']);
        const org = await call(gateway, path, body, { org: 'PharmacyMSP' });
        deepStrictEqual([org.status, org.body.code], [403, 'WRONG_ORGANISATION']);
        const audience = await call(gateway, path, body, { aud: 'medishield' });
        deepStrictEqual([audience.status, audience.body.code], [401, 'INVALID_TOKEN']);
    }
    strictEqual(gateway.calls.length, 0);
});

test('refuses 0 or 101 labels, another field or a wrong type', async () => {
    const gateway = await withKey();
    const bad: unknown[] = [
        {}, [], { labels: [] }, { labels: Array(101).fill(label) }, { labels: label },
        { labels: [label], o: 'PharmacyMSP' }, { labels: [{ ...label, o: 'PharmacyMSP' }] },
        { labels: [{ ...label, mspId: 'PharmacyMSP' }] },
        { labels: [{ unitId: 'u', medicineCode: 'm', batchNo: 'b' }] },
        { labels: [{ unitId: 'u', medicineCode: 'm', batchNo: 'b', expiry: '2028-01-31' }] },
        { labels: [{ ...label, batchNo: 7 }] }, { labels: [{ ...label, batchNo: '' }] },
        { labels: [label, null] }, { labels: ['label'] },
    ];
    for (const sent of bad) {
        const response = await call(gateway, 'sign', sent);
        deepStrictEqual([response.status, response.body.code], [400, 'INVALID_INPUT'], JSON.stringify(sent));
    }
    strictEqual(gateway.calls.length, 0);
    strictEqual((await call(gateway, 'sign', { labels: Array(100).fill(label) })).body.signed.length, 100);
});

test('logs the route and never what was signed', async () => {
    const gateway = await withKey();
    await call(gateway, 'key');
    await call(gateway, 'sign', body);
    await gateway.logged(2);
    deepStrictEqual(gateway.logs.map(line => line.replace(/\d+ms$/, '')),
        ['GET labels/key 200 ', 'POST labels/sign 200 ']);
});

test('reads a P-256 private key, and names only the setting when it cannot', () => {
    const folder = mkdtempSync(join(tmpdir(), 'label-key-'));
    const write = (name: string, text: string) => {
        writeFileSync(join(folder, name), text);
        return join(folder, name);
    };
    const pem = (key: typeof labelKeys.privateKey) => key.export({ type: 'pkcs8', format: 'pem' }).toString();
    strictEqual(loadLabelKey(write('good', pem(labelKeys.privateKey))).asymmetricKeyType, 'ec');
    const bad = [
        join(folder, 'missing'), folder, write('text', 'a-secret-that-must-not-be-shown'),
        write('public', spki()),
        write('curve', pem(generateKeyPairSync('ec', { namedCurve: 'P-384' }).privateKey)),
        write('rsa', pem(generateKeyPairSync('rsa', { modulusLength: 2048 }).privateKey)),
    ];
    for (const path of bad) {
        throws(() => loadLabelKey(path), { message: 'LABEL_KEY_PATH must name a readable, unencrypted P-256 private key' });
    }
});

// The compiled file is in gateway/build/test.
const VECTORS = resolve(__dirname, '../../../docs/label-vectors.json');

test('agrees with the shared vectors in docs/label-vectors.json', async () => {
    const text = readFileSync(VECTORS, 'utf8');
    strictEqual(/PRIVATE KEY/.test(text), false);
    const { vectors } = JSON.parse(text);
    strictEqual(vectors.length, 3);
    strictEqual(vectors.some((vector: { fields: { batchNo: string } }) => /[\u0900-\u097f]/.test(vector.fields.batchNo)), true);
    for (const { name, fields, payload, publicKey, signature, invalidSignature } of vectors) {
        const { mspId, ...rest } = fields;
        strictEqual(labelPayload(mspId, rest), payload, name);
        const bytes = Buffer.from(payload);
        strictEqual(await verifies(publicKey, bytes, Buffer.from(signature, 'base64url')), true, name);
        strictEqual(await verifies(publicKey, bytes, Buffer.from(invalidSignature, 'base64url')), false, name);
    }
});
