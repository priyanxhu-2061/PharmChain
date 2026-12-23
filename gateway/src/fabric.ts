// Sends one operation to the ledger and turns ledger failures into safe HTTP errors.
import { status as grpcStatus, type ServiceError } from '@grpc/grpc-js';
import { GatewayError, type Network, StatusCode } from '@hyperledger/fabric-gateway';
import { ApiError } from './errors';
import type { Operation } from './operations';

export type { Network };

export interface Reply {
    result: unknown;
    txId: string | null;
}

export interface Ledger {
    run(name: string, operation: Operation, args: string[]): Promise<Reply>;
}

// The contract's codes and their HTTP status. Any code not listed here is a conflict (409).
const CONTRACT_STATUS: Record<string, number> = {
    UNAUTHORISED: 403, ORG_NOT_APPROVED: 403, NOT_OWNER: 403, ROLE_NOT_ALLOWED: 403,
    NOT_FOUND: 404,
    INVALID_INPUT: 400, INVALID_EXPIRY: 400, GROUP_TOO_LARGE: 400,
};

const NOT_WRITTEN = 'the ledger could not process the request; nothing was written';

// What the log may say about a failure. Never a message or the gRPC details: they can hold
// addresses, and a peer's reply quotes the contract, which can quote the arguments. So only
// names, a count, and a fixed word of our own.
function causeOf(phase: string, error: unknown) {
    const kind = error === null || error === undefined ? String(error) : error.constructor?.name ?? 'Object';
    if (!(error instanceof GatewayError)) {
        return `phase=${phase} ${kind}`;
    }
    // peerErrors counts the peers that replied with a reason. "no-connection" is gRPC's own
    // wording for a call that never reached one.
    const lost = (error.cause as Partial<ServiceError> | undefined)?.details?.startsWith('No connection established');
    return `phase=${phase} ${kind} ${grpcStatus[error.code] ?? error.code} peerErrors=${error.details.length}`
        + (lost ? ' reason=no-connection' : '');
}

// For failures that happen before anything is sent to the orderer, so nothing was written.
const beforeSending = (phase: 'evaluate' | 'endorse', txId?: string) => (error: unknown): never => {
    if (!(error instanceof GatewayError)) {
        throw error;
    }
    // The peers report the contract's "CODE: text" in the details.
    for (const { message } of error.details) {
        const refused = /^chaincode response 500, ([A-Z_]+): (.*)$/s.exec(message);
        if (refused) {
            const [, code, text] = refused;
            throw new ApiError(CONTRACT_STATUS[code] ?? 409, code, text);
        }
    }
    throw new ApiError(503, 'LEDGER_UNAVAILABLE', NOT_WRITTEN, undefined,
        (txId ? `tx=${txId} ` : '') + causeOf(phase, error));
};

// Contract functions that return nothing give empty bytes.
const parse = (bytes: Uint8Array): unknown =>
    bytes.length ? JSON.parse(Buffer.from(bytes).toString()) : null;

// "connected" resolves when there is a connection to the peer, and rejects if none comes in time.
export function createLedger(network: Pick<Network, 'getContract'>, connected: () => Promise<void>): Ledger {
    return {
        async run(name, { contract, kind }, args) {
            // One chaincode holds several contracts, addressed by class name.
            const target = network.getContract('medishield', contract);
            await connected().catch(() => {
                throw new ApiError(503, 'LEDGER_UNAVAILABLE', NOT_WRITTEN, undefined, 'phase=connect reason=no-connection');
            });
            if (kind === 'evaluate') {
                const bytes = await target.evaluateTransaction(name, ...args).catch(beforeSending('evaluate'));
                return { result: parse(bytes), txId: null };
            }

            // The steps are separate so that we know whether a failure came before or after sending.
            const proposal = target.newProposal(name, { arguments: args });
            const txId = proposal.getTransactionId();
            const transaction = await proposal.endorse().catch(beforeSending('endorse', txId));
            // A lost reply does not prove the orderer refused it, so never say it failed.
            const unknown = (phase: string) => (error: unknown): never => {
                throw new ApiError(504, 'COMMIT_UNKNOWN', 'the transaction was sent but its outcome is unknown',
                    txId, `tx=${txId} ${causeOf(phase, error)}`);
            };
            const commit = await transaction.submit().catch(unknown('submit'));
            const status = await commit.getStatus().catch(unknown('commit-status'));
            if (!status.successful) {
                // Fabric's validation code, by name.
                const validation = Object.entries(StatusCode).find(([, code]) => code === status.code)?.[0] ?? status.code;
                const note = `tx=${txId} phase=commit-status validation=${validation}`;
                // Both mean that data this transaction read had changed by the time it was committed.
                if (status.code === StatusCode.MVCC_READ_CONFLICT || status.code === StatusCode.PHANTOM_READ_CONFLICT) {
                    throw new ApiError(409, 'CONFLICT', 'another transaction changed the same record; try again',
                        undefined, note);
                }
                throw new ApiError(409, 'COMMIT_FAILED', 'Fabric rejected the transaction; nothing was written',
                    txId, note);
            }
            return { result: parse(transaction.getResult()), txId };
        },
    };
}
