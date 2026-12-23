// Connects to the running network as one organisation's application identity.
import { execFileSync } from 'node:child_process';
import { createPrivateKey } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import * as grpc from '@grpc/grpc-js';
import { connect as connectGateway, type Contract, signers } from '@hyperledger/fabric-gateway';

// The compiled file is in e2e/build/src.
const NETWORK = resolve(__dirname, '../../../network');

// Ports, domains and MSP IDs are listed once, in network/orgs.sh, so ask it.
function lookUp(org: string): { port: string; mspId: string; domain: string } {
    const script = 'source "$1"; org_peer_port "$2"; org_msp "$2"; org_domain "$2"';
    const [port, mspId, domain] = execFileSync('bash', ['-c', script, 'bash', join(NETWORK, 'orgs.sh'), org])
        .toString().trim().split('\n');
    return { port, mspId, domain };
}

// Without a deadline, a call to a broken network waits for ever.
const deadline = (seconds: number) => () => ({ deadline: Date.now() + seconds * 1000 });

export async function connect(org: string): Promise<{ contract(name: string): Contract; close(): void }> {
    const { port, mspId, domain } = lookUp(org);
    const dir = join(NETWORK, 'organizations', domain);
    const msp = join(dir, 'users/gateway/msp');

    const tls = grpc.credentials.createSsl(readFileSync(join(dir, 'msp/tlscacerts/ca.crt')));
    // The peer is on this computer, so never send the connection through a web proxy.
    const client = new grpc.Client(`localhost:${port}`, tls, { 'grpc.enable_http_proxy': 0 });
    const gateway = connectGateway({
        client,
        identity: { mspId, credentials: readFileSync(join(msp, 'signcerts/cert.pem')) },
        signer: signers.newPrivateKeySigner(createPrivateKey(readFileSync(join(msp, 'keystore/key.pem')))),
        evaluateOptions: deadline(10),
        endorseOptions: deadline(30),
        submitOptions: deadline(10),
        commitStatusOptions: deadline(60),
    });
    const network = gateway.getNetwork('medichannel');

    return {
        // One chaincode holds several contracts, addressed by class name.
        contract: name => network.getContract('medishield', name),
        close: () => {
            gateway.close();
            client.close();
        },
    };
}
