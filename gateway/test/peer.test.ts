// The real gRPC channel and Fabric client against a stand-in peer, for what a fake network cannot
// show: what happens to the connection when the peer restarts.
import { ok, rejects, strictEqual } from 'node:assert';
import { generateKeyPairSync } from 'node:crypto';
import { after, test } from 'node:test';
import * as grpc from '@grpc/grpc-js';
import { experimental } from '@grpc/grpc-js';
import { connect, signers } from '@hyperledger/fabric-gateway';
import { gateway as protos, peer as peerProtos } from '@hyperledger/fabric-protos';
import { ApiError } from '../src/errors';
import { createLedger } from '../src/fabric';
import { openPeer } from '../src/peer';

// Where the name "moving:peer" points now, and how long a lookup takes. The DNS resolver behaves
// like this: a new address is known only when a lookup has answered.
let address = 0;
const LOOKUP_MS = 100;

experimental.registerResolver('moving', class {
    private timer?: NodeJS.Timeout;
    constructor(_target: unknown, private readonly listener: experimental.ResolverListener) {}
    updateResolution() {
        this.timer ??= setTimeout(() => {
            this.timer = undefined;
            const found = [{ addresses: [{ host: '127.0.0.1', port: address }] }];
            this.listener(experimental.statusOrFromValue(found), {}, null, '');
        }, LOOKUP_MS);
    }
    destroy() {
        clearTimeout(this.timer);
        this.timer = undefined;
    }
    static getDefaultAuthority() {
        return 'peer';
    }
});

let evaluations = 0;

async function startPeer(port = 0) {
    const server = new grpc.Server();
    server.addService({
        evaluate: {
            path: '/gateway.Gateway/Evaluate', requestStream: false, responseStream: false,
            requestDeserialize: (bytes: Buffer) => bytes, requestSerialize: (bytes: Buffer) => bytes,
            responseSerialize: (bytes: Buffer) => bytes, responseDeserialize: (bytes: Buffer) => bytes,
        },
    }, {
        evaluate: (_call: unknown, answer: grpc.sendUnaryData<Buffer>) => {
            evaluations++;
            const result = new peerProtos.Response();
            result.setPayload(Buffer.from('{"ok":true}'));
            const response = new protos.EvaluateResponse();
            response.setResult(result);
            answer(null, Buffer.from(response.serializeBinary()));
        },
    });
    const bound = await new Promise<number>((done, fail) => server.bindAsync(`127.0.0.1:${port}`,
        grpc.ServerCredentials.createInsecure(), (error, chosen) => error ? fail(error) : done(chosen)));
    after(() => server.forceShutdown());
    return { server, port: bound };
}

function startClient() {
    const { client, connected } = openPeer('moving:peer', grpc.credentials.createInsecure());
    const gateway = connect({
        client,
        identity: { mspId: 'ManufacturerMSP', credentials: Buffer.from('certificate') },
        signer: signers.newPrivateKeySigner(generateKeyPairSync('ec', { namedCurve: 'P-256' }).privateKey),
        evaluateOptions: () => ({ deadline: Date.now() + 10_000 }),
    });
    after(() => {
        gateway.close();
        client.close();
    });
    const ledger = createLedger(gateway.getNetwork('medichannel'), connected);
    return () => ledger.run('GetBatch', { contract: 'MedicineContract', args: ['batchId'], kind: 'evaluate' }, ['b']);
}

const pause = (milliseconds: number) => new Promise(done => setTimeout(done, milliseconds));
const refusedAsUnavailable = (error: unknown) => error instanceof ApiError && error.status === 503
    && error.code === 'LEDGER_UNAVAILABLE';

test('reaches a peer that restarted at another address, at the first call', async () => {
    const first = await startPeer();
    address = first.port;
    const read = startClient();
    await read();

    first.server.forceShutdown();
    await pause(50); // the client sees the connection close
    address = (await startPeer()).port;
    ok(address !== first.port);
    evaluations = 0;
    strictEqual((await read()).txId, null);
    strictEqual(evaluations, 1);
});

test('gives 503 within seconds for a peer that is down, and reaches it at once when it is back', async () => {
    const first = await startPeer();
    address = first.port;
    const read = startClient();
    await read();
    first.server.forceShutdown();

    // Long enough for gRPC's usual pauses between connection attempts to grow to several seconds.
    for (const until = Date.now() + 12_000; Date.now() < until;) {
        const start = Date.now();
        await rejects(read(), refusedAsUnavailable);
        ok(Date.now() - start < 5000, `took ${Date.now() - start} ms`);
        await pause(200);
    }
    address = (await startPeer()).port;
    await read();
});
