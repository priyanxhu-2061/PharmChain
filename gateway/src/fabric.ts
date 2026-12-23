// Sends one operation to the ledger and turns ledger failures into safe HTTP errors.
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

// What the log may say about a failure: never its message, which can hold addresses.
const causeOf = (error: unknown) => error instanceof GatewayError
    ? `${error.constructor.name} ${error.code}`
    : (error as Error).constructor.name;

// For failures that happen before anything is sent to the orderer, so nothing was written.
function beforeSending(error: unknown): never {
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
    throw new ApiError(503, 'LEDGER_UNAVAILABLE', 'the ledger could not process the request; nothing was written',
        undefined, causeOf(error));
}

// Contract functions that return nothing give empty bytes.
const parse = (bytes: Uint8Array): unknown =>
    bytes.length ? JSON.parse(Buffer.from(bytes).toString()) : null;

export function createLedger(network: Pick<Network, 'getContract'>): Ledger {
    return {
        async run(name, { contract, kind }, args) {
            // One chaincode holds several contracts, addressed by class name.
            const target = network.getContract('medishield', contract);
            if (kind === 'evaluate') {
                const bytes = await target.evaluateTransaction(name, ...args).catch(beforeSending);
                return { result: parse(bytes), txId: null };
            }

            // The steps are separate so that we know whether a failure came before or after sending.
            const transaction = await target.newProposal(name, { arguments: args }).endorse().catch(beforeSending);
            const txId = transaction.getTransactionId();
            let status;
            try {
                const commit = await transaction.submit();
                status = await commit.getStatus();
            } catch (error) {
                // A lost reply does not prove the orderer refused it, so never say it failed.
                throw new ApiError(504, 'COMMIT_UNKNOWN', 'the transaction was sent but its outcome is unknown',
                    txId, causeOf(error));
            }
            // Both mean that data this transaction read had changed by the time it was committed.
            if (status.code === StatusCode.MVCC_READ_CONFLICT || status.code === StatusCode.PHANTOM_READ_CONFLICT) {
                throw new ApiError(409, 'CONFLICT', 'another transaction changed the same record; try again');
            }
            if (!status.successful) {
                throw new ApiError(409, 'COMMIT_FAILED', 'Fabric rejected the transaction; nothing was written', txId);
            }
            return { result: parse(transaction.getResult()), txId };
        },
    };
}
