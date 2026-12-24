// A running gateway with real tokens and a fake Fabric network, so no test needs a ledger.
import { generateKeyPairSync, type KeyObject } from 'node:crypto';
import { type AddressInfo } from 'node:net';
import { after } from 'node:test';
import { SignJWT } from 'jose';
import { createLedger, type Network } from '../src/fabric';
import { createApp } from '../src/server';
import { createVerifier } from '../src/token';

export const MSP_ID = 'ManufacturerMSP';
export const TX_ID = 'tx-0123456789';

export const newKeys = () => generateKeyPairSync('ec', { namedCurve: 'P-256' });

export const apiKeys = newKeys();
export const publicKeyPem = apiKeys.publicKey.export({ type: 'spki', format: 'pem' }).toString();

export const now = () => Math.floor(Date.now() / 1000);

// Every claim the API puts in a gateway token. A test overrides one, or sets it to undefined to leave it out.
export const claims = (changes: Record<string, unknown> = {}) => ({
    sub: 'user-1', org: MSP_ID, role: 'MANUFACTURER', jti: 'token-1',
    iss: 'medishield-api', aud: 'medishield-gateway', iat: now(), exp: now() + 120, ...changes,
});

export const sign = (changes: Record<string, unknown> = {}, key: KeyObject = apiKeys.privateKey) =>
    new SignJWT(claims(changes)).setProtectedHeader({ alg: 'ES256' }).sign(key);

// What the fake network does at each step. A test replaces the step it wants to break.
export interface Steps {
    evaluate(): Promise<Uint8Array>;
    endorse(): Promise<void>;
    submit(): Promise<void>;
    status(): Promise<{ successful: boolean; code: number }>;
}

export function fakeNetwork(steps: Partial<Steps> = {}) {
    const calls: { contract: string; kind: string; name: string; args: string[] }[] = [];
    const all: Steps = {
        evaluate: async () => Buffer.from('{"ok":true}'),
        endorse: async () => {},
        submit: async () => {},
        status: async () => ({ successful: true, code: 0 }),
        ...steps,
    };
    const network = {
        getContract: (_chaincode: string, contract: string) => ({
            evaluateTransaction: async (name: string, ...args: string[]) => {
                calls.push({ contract, kind: 'evaluate', name, args });
                return all.evaluate();
            },
            newProposal: (name: string, options: { arguments: string[] }) => {
                calls.push({ contract, kind: 'submit', name, args: options.arguments });
                return {
                    getTransactionId: () => TX_ID,
                    endorse: async () => {
                        await all.endorse();
                        return {
                            getTransactionId: () => TX_ID,
                            getResult: () => new Uint8Array(),
                            submit: async () => {
                                await all.submit();
                                return { getStatus: all.status };
                            },
                        };
                    },
                };
            },
        }),
    } as unknown as Network;
    return { network, calls };
}

export async function startGateway(steps: Partial<Steps> = {}, mspId: string = MSP_ID,
    connected: () => Promise<void> = async () => {}, labelKey?: KeyObject) {
    const { network, calls } = fakeNetwork(steps);
    const logs: string[] = [];
    const app = createApp({
        mspId,
        verifyToken: await createVerifier(publicKeyPem, MSP_ID),
        ledger: createLedger(network, connected),
        labelKey,
        log: line => logs.push(line),
    });
    const server = app.listen(0, '127.0.0.1');
    await new Promise(done => server.once('listening', done));
    after(() => new Promise(done => server.close(done)));
    const url = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;

    // Calls one operation. A string body is sent as it is, to test broken JSON.
    async function post(name: string, body: unknown, token?: string) {
        const response = await fetch(`${url}/operations/${name}`, {
            method: 'POST',
            headers: {
                'content-type': 'application/json',
                ...(token === undefined ? {} : { authorization: `Bearer ${token}` }),
            },
            body: typeof body === 'string' ? body : JSON.stringify(body),
        });
        const text = await response.text();
        return { status: response.status, text, body: JSON.parse(text) };
    }

    // The log line is written when the response closes, which can be just after the caller has it.
    async function logged(count: number) {
        for (let tries = 0; logs.length < count && tries < 200; tries++) {
            await new Promise(done => setTimeout(done, 10));
        }
    }

    return { url, post, calls, logs, logged };
}
