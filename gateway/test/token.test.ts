import { deepStrictEqual, strictEqual } from 'node:assert';
import { test } from 'node:test';
import { SignJWT, UnsecuredJWT } from 'jose';
import { apiKeys, MSP_ID, newKeys, publicKeyPem, sign, startGateway } from './support';

const gateway = startGateway();

async function refused(token: string | undefined, status: number, code: string) {
    const { post, calls } = await gateway;
    const response = await post('GetOrganisation', { mspId: MSP_ID }, token);
    strictEqual(response.status, status);
    strictEqual(response.body.code, code);
    strictEqual(calls.length, 0, 'a refused request must not reach Fabric');
}

// The same claims the API would send, for tokens signed the wrong way.
const claims = () => ({ org: MSP_ID, sub: 'user-1', iss: 'medishield-api', aud: 'medishield',
    exp: Math.floor(Date.now() / 1000) + 900 });

test('refuses a request with no token', () => refused(undefined, 401, 'INVALID_TOKEN'));

test("refuses another organisation's token", async () => {
    await refused(await sign({ org: 'PharmacyMSP' }), 403, 'WRONG_ORGANISATION');
});

test('refuses an expired token', async () => {
    await refused(await sign({ expires: Math.floor(Date.now() / 1000) - 60 }), 401, 'INVALID_TOKEN');
});

test('refuses a token that never expires', async () => {
    await refused(await sign({ expires: null }), 401, 'INVALID_TOKEN');
});

test('refuses alg none', async () => {
    await refused(new UnsecuredJWT(claims()).encode(), 401, 'INVALID_TOKEN');
});

test('refuses HS256 signed with the public key', async () => {
    const token = await new SignJWT(claims()).setProtectedHeader({ alg: 'HS256' })
        .sign(Buffer.from(publicKeyPem));
    await refused(token, 401, 'INVALID_TOKEN');
});

test('refuses a wrong issuer or audience', async () => {
    await refused(await sign({ issuer: 'someone-else' }), 401, 'INVALID_TOKEN');
    await refused(await sign({ audience: 'someone-else' }), 401, 'INVALID_TOKEN');
});

test('refuses a token signed by another key', async () => {
    await refused(await sign({ key: newKeys().privateKey }), 401, 'INVALID_TOKEN');
});

test('accepts a valid token of this organisation', async () => {
    const { post, calls } = await gateway;
    const response = await post('GetOrganisation', { mspId: MSP_ID }, await sign({ key: apiKeys.privateKey }));
    strictEqual(response.status, 200);
    deepStrictEqual(calls, [{ contract: 'OrganisationContract', kind: 'evaluate', name: 'GetOrganisation', args: [MSP_ID] }]);
});
