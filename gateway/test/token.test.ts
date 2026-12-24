import { deepStrictEqual, strictEqual } from 'node:assert';
import { test } from 'node:test';
import { SignJWT, UnsecuredJWT } from 'jose';
import { claims, MSP_ID, newKeys, now, publicKeyPem, sign, startGateway } from './support';

const gateway = startGateway();

async function refused(token: string | undefined, status: number, code: string) {
    const { post, calls } = await gateway;
    const response = await post('GetOrganisation', { mspId: MSP_ID }, token);
    strictEqual(response.status, status);
    strictEqual(response.body.code, code);
    strictEqual(calls.length, 0, 'a refused request must not reach Fabric');
}

test('refuses a request with no token', () => refused(undefined, 401, 'INVALID_TOKEN'));

test("refuses another organisation's token", async () => {
    await refused(await sign({ org: 'PharmacyMSP' }), 403, 'WRONG_ORGANISATION');
});

test('refuses an expired token', async () => {
    await refused(await sign({ iat: now() - 100, exp: now() - 10 }), 401, 'INVALID_TOKEN');
});

test('refuses a token older than 2 minutes, however late it expires', async () => {
    await refused(await sign({ iat: now() - 130, exp: now() + 24 * 3600 }), 401, 'INVALID_TOKEN');
});

// What the browser holds: the API accepts it, so a gateway must not.
test("refuses a user's session token", async () => {
    const session = { aud: 'medishield', admin: false, csrf: 'csrf-value', exp: now() + 900 };
    await refused(await sign(session), 401, 'INVALID_TOKEN');
});

test('refuses a token that lacks any one claim', async () => {
    for (const claim of ['iss', 'aud', 'sub', 'org', 'role', 'iat', 'exp', 'jti']) {
        await refused(await sign({ [claim]: undefined }), 401, 'INVALID_TOKEN');
    }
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
    await refused(await sign({ iss: 'someone-else' }), 401, 'INVALID_TOKEN');
    await refused(await sign({ aud: 'someone-else' }), 401, 'INVALID_TOKEN');
});

test('refuses a token signed by another key', async () => {
    await refused(await sign({}, newKeys().privateKey), 401, 'INVALID_TOKEN');
});

test('accepts a valid token of this organisation', async () => {
    const { post, calls } = await gateway;
    const response = await post('GetOrganisation', { mspId: MSP_ID }, await sign());
    strictEqual(response.status, 200);
    deepStrictEqual(calls, [{ contract: 'OrganisationContract', kind: 'evaluate', name: 'GetOrganisation', args: [MSP_ID] }]);
});
