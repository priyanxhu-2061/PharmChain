import type { Batch } from '../batches/BatchState';

// Why no recall of a batch can be asked for, or null: RequestRecall in chaincode/src/recall.ts. An
// expired batch can be recalled. The contract decides: this only spares the user a refusal.
export function whyNoRecall({ status, pending, recallStatus }: Batch): string | null {
    if (recallStatus === 'RECALLED') {
        return 'This batch is recalled already.';
    }
    if (recallStatus === 'REQUESTED') {
        return 'A recall is already requested. The regulator must decide about it first.';
    }
    if (status !== 'COMMITTED') {
        return 'The ledger has not confirmed this batch yet.';
    }
    return pending ? 'An earlier change of this batch must be settled first.' : null;
}
