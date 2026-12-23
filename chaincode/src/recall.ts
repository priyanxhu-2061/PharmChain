import { Context, Contract, Returns, Transaction } from 'fabric-contract-api';
import { ALL_ROLES, type Batch, type Recall, type RecallFlag } from './model';
import { checkHash, checkId, emit, fail, find, load, requireCaller, save } from './support';

// Only an open recall can be decided, so an active recall can never be refused afterwards.
async function loadOpen(ctx: Context, recallId: string): Promise<Recall> {
    await requireCaller(ctx, 'REGULATOR');
    checkId(recallId, 'recallId');
    const recall = await load<Recall>(ctx, 'RECALL', recallId);
    if (recall.status !== 'OPEN') {
        fail('INVALID_STATE', `recall ${recallId} is already ${recall.status}`);
    }
    return recall;
}

// A recall is a flag on the batch. Units and shipments are not written, so their history
// still shows where each pack was.
async function flagBatch(ctx: Context, batchId: string, recallStatus: RecallFlag): Promise<void> {
    const batch = await load<Batch>(ctx, 'BATCH', batchId);
    await save<Batch>(ctx, 'BATCH', batchId, { ...batch, recallStatus });
}

export class RecallContract extends Contract {
    constructor() {
        super('RecallContract');
    }

    // An expired batch can still be recalled, so expiry is not checked.
    @Transaction()
    async RequestRecall(ctx: Context, recallId: string, batchId: string, reasonHash: string): Promise<void> {
        const { mspId, role } = await requireCaller(ctx, 'MANUFACTURER', 'REGULATOR');
        checkId(recallId, 'recallId');
        checkId(batchId, 'batchId');
        checkHash(reasonHash, 'reasonHash');
        if (await find(ctx, 'RECALL', recallId)) {
            fail('ALREADY_EXISTS', `recall ${recallId} already exists`);
        }
        const batch = await load<Batch>(ctx, 'BATCH', batchId);
        if (role === 'MANUFACTURER' && batch.manufacturerMsp !== mspId) {
            fail('UNAUTHORISED', `${mspId} did not make batch ${batchId}`);
        }
        // This allows one open recall per batch, and none once it is recalled.
        if (batch.recallStatus !== 'NONE') {
            fail('INVALID_STATE', `batch ${batchId} recall status is ${batch.recallStatus}`);
        }
        const recall: Recall = { recallId, batchId, requestedBy: mspId, reasonHash, rejectionReasonHash: '', status: 'OPEN' };
        await save<Recall>(ctx, 'RECALL', recallId, recall);
        await flagBatch(ctx, batchId, 'REQUESTED');
        emit(ctx, 'RecallRequested', { recallId, batchId });
    }

    @Transaction()
    async ApproveRecall(ctx: Context, recallId: string): Promise<void> {
        const recall = await loadOpen(ctx, recallId);
        await save<Recall>(ctx, 'RECALL', recallId, { ...recall, status: 'APPROVED' });
        await flagBatch(ctx, recall.batchId, 'RECALLED');
        emit(ctx, 'RecallApproved', { recallId, batchId: recall.batchId });
    }

    // The request's reason is kept beside the reason for refusing it.
    @Transaction()
    async RejectRecall(ctx: Context, recallId: string, reasonHash: string): Promise<void> {
        const recall = await loadOpen(ctx, recallId);
        checkHash(reasonHash, 'reasonHash');
        await save<Recall>(ctx, 'RECALL', recallId, { ...recall, status: 'REJECTED', rejectionReasonHash: reasonHash });
        await flagBatch(ctx, recall.batchId, 'NONE');
        emit(ctx, 'RecallRejected', { recallId, batchId: recall.batchId });
    }

    // The stored record, for comparing other copies of the data with the ledger.
    @Transaction(false)
    @Returns('string')
    async GetRecall(ctx: Context, recallId: string): Promise<string> {
        await requireCaller(ctx, ...ALL_ROLES);
        checkId(recallId, 'recallId');
        return JSON.stringify(await load<Recall>(ctx, 'RECALL', recallId));
    }
}
