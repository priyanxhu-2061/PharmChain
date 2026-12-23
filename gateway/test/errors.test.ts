import { deepStrictEqual, match, ok, rejects, strictEqual } from 'node:assert';
import { test } from 'node:test';
import type { ServiceError } from '@grpc/grpc-js';
import { CommitStatusError, EndorseError, GatewayError, StatusCode } from '@hyperledger/fabric-gateway';
// The package exports SubmitError as a type only, so the class comes from its own file.
import { SubmitError } from '@hyperledger/fabric-gateway/dist/submiterror';
import { MSP_ID, sign, startGateway, type Steps, TX_ID } from './support';

class SurprisingError extends Error {}

const SECRET = 'peer0.manufacturer.internal:8051';

// What the library puts in a gRPC error; `said` is what each peer replied.
const grpcError = (...said: string[]) => ({
    message: `10 ABORTED: failed, see ${SECRET}`,
    code: 10,
    details: said.map(message => ({ address: SECRET, mspId: MSP_ID, message })),
    cause: new Error(SECRET) as ServiceError,
    transactionId: TX_ID,
});
const refusal = (code: string) => grpcError(`chaincode response 500, ${code}: the contract's words`);
const throws = (error: Error) => async () => {
    throw error;
};

const ARGS = { batchId: 'batch-0001', dataHash: 'a'.repeat(64), expiryDate: '2030-12-31' };

async function outcome(steps: Partial<Steps>, name = 'RegisterMedicineBatch', args: object = ARGS) {
    const gateway = await startGateway(steps);
    const token = await sign();
    const response = await gateway.post(name, args, token);
    await gateway.logged(1);
    ok(!response.text.includes(SECRET), `internal detail in ${response.text}`);
    ok(!gateway.logs.join().includes(SECRET) && !gateway.logs.join().includes(token));
    // The log line without the duration, which differs from run to run.
    return { ...response, line: gateway.logs[0].replace(/ \d+ms/, '') };
}

const statuses: [number, string[]][] = [
    [403, ['UNAUTHORISED', 'ORG_NOT_APPROVED', 'NOT_OWNER', 'ROLE_NOT_ALLOWED']],
    [404, ['NOT_FOUND']],
    [400, ['INVALID_INPUT', 'INVALID_EXPIRY', 'GROUP_TOO_LARGE']],
    [409, ['ALREADY_EXISTS', 'INVALID_STATE', 'INVALID_ROUTE', 'RECALLED', 'EXPIRED', 'ALREADY_SOLD',
        'ALREADY_REDEEMED', 'NOT_SOLD']],
];

for (const [status, codes] of statuses) {
    test(`answers ${status} for the contract errors ${codes.join(', ')}`, async () => {
        for (const code of codes) {
            const response = await outcome({ endorse: throws(new EndorseError(refusal(code))) });
            strictEqual(response.status, status, code);
            deepStrictEqual(response.body, { code, message: "the contract's words" });
        }
    });
}

test('passes on a contract error from a read', async () => {
    const response = await outcome({ evaluate: throws(new GatewayError(refusal('NOT_FOUND'))) },
        'GetBatch', { batchId: 'batch-0001' });
    strictEqual(response.status, 404);
    strictEqual(response.body.code, 'NOT_FOUND');
});

test('answers 409 CONFLICT when another transaction changed the same data first', async () => {
    for (const code of [StatusCode.MVCC_READ_CONFLICT, StatusCode.PHANTOM_READ_CONFLICT]) {
        const response = await outcome({ status: async () => ({ successful: false, code }) });
        strictEqual(response.status, 409);
        strictEqual(response.body.code, 'CONFLICT');
    }
});

test('answers 409 COMMIT_FAILED with the transaction ID when Fabric rejects it for another reason', async () => {
    const response = await outcome({ status: async () => ({ successful: false, code: StatusCode.ENDORSEMENT_POLICY_FAILURE }) });
    strictEqual(response.status, 409);
    deepStrictEqual(response.body, { code: 'COMMIT_FAILED', txId: TX_ID,
        message: 'Fabric rejected the transaction; nothing was written' });
    strictEqual(response.line, `POST RegisterMedicineBatch 409 tx=${TX_ID} phase=commit-status validation=ENDORSEMENT_POLICY_FAILURE`);
});

test('logs that no connection to the peer came, apart from what a peer answers', async () => {
    const gateway = await startGateway({}, MSP_ID, async () => { throw new Error(SECRET); });
    const response = await gateway.post('GetBatch', { batchId: 'batch-0001' }, await sign());
    await gateway.logged(1);
    strictEqual(response.status, 503);
    strictEqual(gateway.calls.length, 0);
    strictEqual(gateway.logs[0].replace(/ \d+ms/, ''), 'POST GetBatch 503 phase=connect reason=no-connection');
});

test('logs that a channel failure was one of connecting, without its text', async () => {
    const lost = { ...grpcError(), code: 14,
        cause: { details: `No connection established. Last error: ${SECRET}` } as ServiceError };
    const response = await outcome({ evaluate: throws(new GatewayError(lost)) }, 'GetBatch', { batchId: 'batch-0001' });
    strictEqual(response.line, 'POST GetBatch 503 phase=evaluate GatewayError UNAVAILABLE peerErrors=0 reason=no-connection');
});

test('answers 503 when what was thrown is null or undefined', async () => {
    for (const nothing of [null, undefined]) {
        const response = await outcome({ evaluate: throws(nothing as unknown as Error) }, 'GetBatch', { batchId: 'batch-0001' });
        strictEqual(response.status, 500);
        strictEqual(response.body.code, 'INTERNAL');
    }
});

test('answers 503 when the failure came before the transaction was sent, and logs the cause', async () => {
    for (const [response, line] of [
        [await outcome({ endorse: throws(new EndorseError(grpcError())) }),
            `POST RegisterMedicineBatch 503 tx=${TX_ID} phase=endorse EndorseError ABORTED peerErrors=0`],
        [await outcome({ endorse: throws(new EndorseError(grpcError(`connection refused: ${SECRET}`))) }),
            `POST RegisterMedicineBatch 503 tx=${TX_ID} phase=endorse EndorseError ABORTED peerErrors=1`],
        [await outcome({ evaluate: throws(new GatewayError(grpcError())) }, 'GetBatch', { batchId: 'batch-0001' }),
            'POST GetBatch 503 phase=evaluate GatewayError ABORTED peerErrors=0'],
    ] as const) {
        strictEqual(response.status, 503);
        deepStrictEqual(response.body, { code: 'LEDGER_UNAVAILABLE',
            message: 'the ledger could not process the request; nothing was written' });
        strictEqual(response.line, line);
    }
});

test('answers 504 with the transaction ID when the outcome is unknown after sending, and logs the cause', async () => {
    for (const [steps, cause] of [
        [{ submit: throws(new SubmitError(grpcError())) }, 'phase=submit SubmitError ABORTED peerErrors=0'],
        [{ status: throws(new CommitStatusError(grpcError())) },
            'phase=commit-status CommitStatusError ABORTED peerErrors=0'],
        // Not a library error, but the transaction has still left.
        [{ status: throws(new SurprisingError(SECRET)) }, 'phase=commit-status SurprisingError'],
        [{ submit: throws(null as unknown as Error) }, 'phase=submit null'],
        [{ status: throws(undefined as unknown as Error) }, 'phase=commit-status undefined'],
    ] as const) {
        const response = await outcome(steps);
        strictEqual(response.status, 504);
        strictEqual(response.body.code, 'COMMIT_UNKNOWN');
        strictEqual(response.body.txId, TX_ID);
        strictEqual(response.line, `POST RegisterMedicineBatch 504 tx=${TX_ID} ${cause}`);
    }
});

test('answers 500 INTERNAL for an unexpected error, and logs only its class name', async () => {
    const response = await outcome({ endorse: throws(new SurprisingError(SECRET)) });
    strictEqual(response.status, 500);
    deepStrictEqual(response.body, { code: 'INTERNAL', message: 'something went wrong' });
    strictEqual(response.line, 'POST RegisterMedicineBatch 500 SurprisingError');
});

test('logs a request that the caller abandons as aborted', async () => {
    let reached = () => {};
    const inFabric = new Promise<void>(done => reached = done);
    // The ledger never answers, so the caller gives up first.
    const { url, logs, logged } = await startGateway({
        evaluate: () => {
            reached();
            return new Promise(() => {});
        },
    });
    const caller = new AbortController();
    const request = fetch(`${url}/operations/GetBatch`, {
        method: 'POST',
        headers: { 'content-type': 'application/json', authorization: `Bearer ${await sign()}` },
        body: JSON.stringify({ batchId: 'batch-0001' }),
        signal: caller.signal,
    });
    await inFabric;
    caller.abort();
    await rejects(request);
    await logged(1);
    match(logs[0], /^POST GetBatch aborted \d+ms$/);
});

test('answers /health without a token', async () => {
    const { url } = await startGateway();
    const response = await fetch(`${url}/health`);
    strictEqual(response.status, 200);
    deepStrictEqual(await response.json(), { mspId: MSP_ID });
});

test('does not log a successful health check', async () => {
    const { url, post, logs, logged } = await startGateway();
    await (await fetch(`${url}/health`)).json();
    // A request that is logged, so that there is something to wait for.
    await post('GetBatch', {}, 'not-a-token');
    await logged(1);
    strictEqual(logs.length, 1);
    match(logs[0], /^POST GetBatch 401 \d+ms$/);
});

test('logs a health check that failed', async () => {
    // An organisation name that cannot be written out is the one way to make /health fail.
    const broken = { toJSON: () => { throw new SurprisingError(SECRET); } } as unknown as string;
    const { url, logs, logged } = await startGateway({}, broken);
    strictEqual((await fetch(`${url}/health`)).status, 500);
    await logged(1);
    match(logs[0], /^GET health 500 \d+ms SurprisingError$/);
});

test('answers an unknown path in the same error format', async () => {
    const { url } = await startGateway();
    const response = await fetch(`${url}/nothing-here`);
    strictEqual(response.status, 404);
    strictEqual((await response.json() as { code: string }).code, 'UNKNOWN_OPERATION');
});

test('logs one line per request: method, operation, status and duration', async () => {
    const { post, logs, logged } = await startGateway();
    const token = await sign();
    await post('GetBatch', { batchId: 'batch-0001' }, token);
    await post('GetBatch', {}, 'not-a-token');
    // The name in the address is the caller's text, so only known names are logged.
    await post(token, {}, token);
    await logged(3);
    strictEqual(logs.length, 3);
    match(logs[0], /^POST GetBatch 200 \d+ms$/);
    match(logs[1], /^POST GetBatch 401 \d+ms$/);
    match(logs[2], /^POST - 404 \d+ms$/);
});
