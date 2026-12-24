// Starts the gateway for one organisation and stops it cleanly.
import { createPrivateKey } from 'node:crypto';
import { readFileSync } from 'node:fs';
import * as grpc from '@grpc/grpc-js';
import { connect, signers } from '@hyperledger/fabric-gateway';
import { loadConfig } from './config';
import { createLedger } from './fabric';
import { loadLabelKey } from './labels';
import { openPeer } from './peer';
import { createApp } from './server';
import { createVerifier } from './token';

// Without a deadline, a call to a broken network waits for ever.
const deadline = (seconds: number) => () => ({ deadline: Date.now() + seconds * 1000 });

async function main(): Promise<void> {
    const config = loadConfig(process.env);
    // A wrong file stops the start, before anything is connected.
    const labelKey = config.labelKeyPath ? loadLabelKey(config.labelKeyPath) : undefined;

    const { client, connected } = openPeer(config.peerEndpoint,
        grpc.credentials.createSsl(readFileSync(config.tlsRootPath)),
        config.peerHostAlias ? { 'grpc.ssl_target_name_override': config.peerHostAlias } : {});
    const gateway = connect({
        client,
        identity: { mspId: config.mspId, credentials: readFileSync(config.certPath) },
        signer: signers.newPrivateKeySigner(createPrivateKey(readFileSync(config.keyPath))),
        evaluateOptions: deadline(10),
        endorseOptions: deadline(30),
        submitOptions: deadline(10),
        commitStatusOptions: deadline(60),
    });

    const app = createApp({
        mspId: config.mspId,
        verifyToken: await createVerifier(readFileSync(config.tokenPublicKeyPath, 'utf8'), config.mspId),
        ledger: createLedger(gateway.getNetwork('medichannel'), connected),
        labelKey,
        log: line => console.log(line),
    });
    const server = app.listen(config.port, error => {
        if (error) {
            throw error;
        }
        console.log(`gateway for ${config.mspId} listening on port ${config.port}`);
    });

    // Docker sends SIGTERM. Finish the requests in hand, then let the process end by itself.
    const stop = () => server.close(() => {
        gateway.close();
        client.close();
    });
    process.once('SIGTERM', stop);
    process.once('SIGINT', stop);
}

main().catch((error: Error) => {
    console.error(`gateway could not start: ${error.message}`);
    process.exit(1);
});
