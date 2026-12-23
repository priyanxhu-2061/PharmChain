import { Context, Contract, Returns, Transaction } from 'fabric-contract-api';
import type { Batch, RecallFlag, Unit, UnitStatus } from './model';
import { checkId, claimedDate, emit, fail, load, requireCaller, save } from './support';

interface VerifyResult { unitId: string; batchId: string; status: UnitStatus; dataHash: string; expiryDate: string; recallStatus: RecallFlag; manufacturerMsp: string }
interface HistoryEntry { txId: string; timestamp: string; unit: Unit }

async function loadUnit(ctx: Context, unitId: string): Promise<Unit> {
    checkId(unitId, 'unitId');
    return load<Unit>(ctx, 'UNIT', unitId);
}

export class VerificationContract extends Contract {
    constructor() {
        super('VerificationContract');
    }

    // A unit can be sold only once, so a cloned label cannot be sold a second time.
    @Transaction()
    async RecordSale(ctx: Context, unitId: string): Promise<void> {
        const { mspId } = await requireCaller(ctx, 'PHARMACY');
        const unit = await loadUnit(ctx, unitId);
        if (unit.ownerMsp !== mspId) {
            fail('NOT_OWNER', `${mspId} does not own unit ${unitId}`);
        }
        if (unit.status === 'SOLD' || unit.status === 'REDEEMED') {
            fail('ALREADY_SOLD', `unit ${unitId} has already been sold`);
        }
        // This also leaves units in transit untouched, as the shipment functions expect.
        if (unit.status !== 'AT_PHARMACY') {
            fail('INVALID_STATE', `unit ${unitId} is ${unit.status}`);
        }
        const batch = await load<Batch>(ctx, 'BATCH', unit.batchId);
        if (batch.recallStatus === 'RECALLED') {
            fail('RECALLED', `batch ${batch.batchId} is recalled`);
        }
        // The expiry date itself is still a valid day to sell.
        if (claimedDate(ctx) > batch.expiryDate) {
            fail('EXPIRED', `unit ${unitId} expired after ${batch.expiryDate}`);
        }
        await save<Unit>(ctx, 'UNIT', unitId, { ...unit, status: 'SOLD' });
        emit(ctx, 'UnitSold', { unitId, batchId: unit.batchId });
    }

    // The scratch code never reaches the ledger. The contract trusts the regulator's service to
    // have checked it, and that trust is attributable to the regulator's certificate.
    // Expiry is not checked: a pack sold in time may be redeemed later.
    @Transaction()
    async RedeemUnit(ctx: Context, unitId: string): Promise<void> {
        await requireCaller(ctx, 'REGULATOR');
        const unit = await loadUnit(ctx, unitId);
        if (unit.status === 'REDEEMED') {
            fail('ALREADY_REDEEMED', `unit ${unitId} has already been redeemed`);
        }
        if (unit.status !== 'SOLD') {
            fail('NOT_SOLD', `unit ${unitId} has not been sold`);
        }
        const batch = await load<Batch>(ctx, 'BATCH', unit.batchId);
        if (batch.recallStatus === 'RECALLED') {
            fail('RECALLED', `batch ${batch.batchId} is recalled`);
        }
        await save<Unit>(ctx, 'UNIT', unitId, { ...unit, status: 'REDEEMED' });
        emit(ctx, 'UnitRedeemed', { unitId, batchId: unit.batchId });
    }

    // Open to every channel member, so no requireCaller.
    @Transaction(false)
    @Returns('string')
    async VerifyMedicine(ctx: Context, unitId: string): Promise<string> {
        const { batchId, status, dataHash } = await loadUnit(ctx, unitId);
        const { expiryDate, recallStatus, manufacturerMsp } = await load<Batch>(ctx, 'BATCH', batchId);
        const result: VerifyResult = { unitId, batchId, status, dataHash, expiryDate, recallStatus, manufacturerMsp };
        return JSON.stringify(result);
    }

    // History reads are not re-checked at commit, so no function that writes may use them.
    @Transaction(false)
    @Returns('string')
    async GetMedicineHistory(ctx: Context, unitId: string): Promise<string> {
        await requireCaller(ctx, 'REGULATOR', 'MANUFACTURER', 'DISTRIBUTOR', 'PHARMACY');
        checkId(unitId, 'unitId');
        const entries: HistoryEntry[] = [];
        for await (const { txId, timestamp, value } of ctx.stub.getHistoryForKey(ctx.stub.createCompositeKey('UNIT', [unitId]))) {
            // The types say Long, but history gives a plain number at run time.
            const seconds = typeof timestamp.seconds === 'number' ? timestamp.seconds : timestamp.seconds.toNumber();
            entries.push({
                txId,
                timestamp: new Date(seconds * 1000 + timestamp.nanos / 1_000_000).toISOString(),
                unit: JSON.parse(Buffer.from(value).toString()) as Unit,
            });
        }
        if (entries.length === 0) {
            fail('NOT_FOUND', `no UNIT with ID ${unitId}`);
        }
        // Fabric lists newest first. Reversing gives commit order; sorting by timestamp
        // would not, because each client chooses its own transaction's timestamp.
        return JSON.stringify(entries.reverse());
    }
}
