import { Context, Contract, Returns, Transaction } from 'fabric-contract-api';
import { ALL_ROLES, type Batch, type Unit } from './model';
import { checkDate, checkHash, checkId, checkNoRepeats, claimedDate, emit, fail, find, load, parseList, requireCaller, save } from './support';

interface NewUnit { unitId: string; dataHash: string }

// The list comes from the client, so check its shape before trusting any field.
function checkUnit(entry: unknown): NewUnit {
    const unit = entry as NewUnit;
    if (typeof unit !== 'object' || unit === null || Object.keys(unit).length !== 2
        || typeof unit.unitId !== 'string' || typeof unit.dataHash !== 'string') {
        fail('INVALID_INPUT', 'each unit must be an object with a unitId string and a dataHash string');
    }
    checkId(unit.unitId, 'unitId');
    checkHash(unit.dataHash, 'dataHash');
    return unit;
}

export class MedicineContract extends Contract {
    constructor() {
        super('MedicineContract');
    }

    @Transaction()
    async RegisterMedicineBatch(ctx: Context, batchId: string, dataHash: string, expiryDate: string): Promise<void> {
        const { mspId } = await requireCaller(ctx, 'MANUFACTURER');
        checkId(batchId, 'batchId');
        checkHash(dataHash, 'dataHash');
        checkDate(expiryDate, 'expiryDate');
        // YYYY-MM-DD strings sort in date order.
        if (expiryDate <= claimedDate(ctx)) {
            fail('INVALID_EXPIRY', 'expiryDate must be after today');
        }
        if (await find(ctx, 'BATCH', batchId)) {
            fail('ALREADY_EXISTS', `batch ${batchId} is already registered`);
        }
        const batch: Batch = { batchId, manufacturerMsp: mspId, dataHash, expiryDate, recallStatus: 'NONE' };
        await save(ctx, 'BATCH', batchId, batch);
        emit(ctx, 'BatchRegistered', { batchId });
    }

    // The batch is only read, never written, so groups for one batch can run in parallel.
    @Transaction()
    async RegisterMedicineUnits(ctx: Context, batchId: string, unitsJson: string): Promise<void> {
        const { mspId } = await requireCaller(ctx, 'MANUFACTURER');
        checkId(batchId, 'batchId');
        const units = parseList(unitsJson, 'unitsJson').map(checkUnit);
        const batch = await load<Batch>(ctx, 'BATCH', batchId);
        if (batch.manufacturerMsp !== mspId) {
            fail('UNAUTHORISED', `${mspId} did not make batch ${batchId}`);
        }
        if (batch.recallStatus === 'RECALLED') {
            fail('RECALLED', `batch ${batchId} is recalled`);
        }
        // The expiry date itself is still allowed, as for sales. TransferMedicine does not check
        // expiry: expired packs may still be shipped, but not sold.
        if (claimedDate(ctx) > batch.expiryDate) {
            fail('EXPIRED', `batch ${batchId} expired after ${batch.expiryDate}`);
        }
        checkNoRepeats(units.map(u => u.unitId), 'unitsJson');
        for (const { unitId, dataHash } of units) {
            if (await find(ctx, 'UNIT', unitId)) {
                fail('ALREADY_EXISTS', `unit ${unitId} is already registered`);
            }
            const unit: Unit = { unitId, batchId, ownerMsp: mspId, status: 'REGISTERED', dataHash, currentShipmentId: '' };
            await save(ctx, 'UNIT', unitId, unit);
        }
        emit(ctx, 'UnitsRegistered', { batchId, count: units.length });
    }

    // The stored record, for comparing other copies of the data with the ledger.
    @Transaction(false)
    @Returns('string')
    async GetBatch(ctx: Context, batchId: string): Promise<string> {
        await requireCaller(ctx, ...ALL_ROLES);
        checkId(batchId, 'batchId');
        return JSON.stringify(await load<Batch>(ctx, 'BATCH', batchId));
    }
}
