import { Context, Contract, Returns, Transaction } from 'fabric-contract-api';
import { ALL_ROLES, type Organisation, type Role, ROLE_BY_MSP, type Shipment, type Unit, type UnitStatus } from './model';
import { checkHash, checkId, checkMspId, checkNoRepeats, emit, fail, find, load, loadUnrecalledBatch, parseList, requireCaller, save } from './support';

// The only permitted moves, by the sender's role. A unit leaves from `holds` (and returns
// there if rejected), goes only to a `receiver`, and on acceptance becomes `arrives`.
const ROUTES: Partial<Record<Role, { holds: UnitStatus; receiver: Role; arrives: UnitStatus }>> = {
    MANUFACTURER: { holds: 'REGISTERED', receiver: 'DISTRIBUTOR', arrives: 'AT_DISTRIBUTOR' },
    DISTRIBUTOR: { holds: 'AT_DISTRIBUTOR', receiver: 'PHARMACY', arrives: 'AT_PHARMACY' },
};

function checkUnitId(entry: unknown): string {
    // The type check matters: the pattern test alone would accept the number 12345678.
    if (typeof entry !== 'string') {
        fail('INVALID_INPUT', 'each unitId must be a string');
    }
    checkId(entry, 'unitId');
    return entry;
}

// Invariant: every unit of an OPEN shipment stays IN_TRANSIT with that currentShipmentId.
// No other function changes a unit in that state, so accepting, rejecting and cancelling
// do not check the units' state or owner again.

// Many units share a batch, so each batch is read once.
async function refuseRecalled(ctx: Context, units: Unit[]): Promise<void> {
    for (const batchId of new Set(units.map(u => u.batchId))) {
        await loadUnrecalledBatch(ctx, batchId);
    }
}

// A shipment is answered or cancelled only once.
function checkOpen({ shipmentId, status }: Shipment): void {
    if (status !== 'OPEN') {
        fail('INVALID_STATE', `shipment ${shipmentId} is already ${status}`);
    }
}

// Only the named receiver may answer a shipment, and only once.
async function loadForReceiver(ctx: Context, shipmentId: string): Promise<Shipment> {
    const { mspId } = await requireCaller(ctx, 'DISTRIBUTOR', 'PHARMACY');
    checkId(shipmentId, 'shipmentId');
    const shipment = await load<Shipment>(ctx, 'SHIP', shipmentId);
    if (shipment.toMsp !== mspId) {
        fail('UNAUTHORISED', `${mspId} is not the receiver of shipment ${shipmentId}`);
    }
    checkOpen(shipment);
    return shipment;
}

// One at a time, so that every peer reports the same first error.
async function loadUnits(ctx: Context, unitIds: string[]): Promise<Unit[]> {
    const units: Unit[] = [];
    for (const unitId of unitIds) {
        units.push(await load<Unit>(ctx, 'UNIT', unitId));
    }
    return units;
}

// Events stay small: the unit list is on the shipment record.
function announce(ctx: Context, name: string, { shipmentId, fromMsp, toMsp, unitIds }: Shipment): void {
    emit(ctx, name, { shipmentId, fromMsp, toMsp, count: unitIds.length });
}

// Ends an open shipment without a handover: the sender gets its units back.
async function returnUnits(ctx: Context, shipment: Shipment, status: 'REJECTED' | 'CANCELLED', reasonHash: string): Promise<void> {
    checkHash(reasonHash, 'reasonHash');
    const units = await loadUnits(ctx, shipment.unitIds);

    // The sender's role is fixed, so this works even if the sender is now suspended.
    const { holds } = ROUTES[ROLE_BY_MSP[shipment.fromMsp]]!;
    for (const unit of units) {
        await save<Unit>(ctx, 'UNIT', unit.unitId, { ...unit, status: holds, currentShipmentId: '' });
    }
    await save<Shipment>(ctx, 'SHIP', shipment.shipmentId, { ...shipment, status, reasonHash });
}

export class ShipmentContract extends Contract {
    constructor() {
        super('ShipmentContract');
    }

    // Ownership stays with the sender until the receiver accepts.
    @Transaction()
    async TransferMedicine(ctx: Context, shipmentId: string, toMsp: string, unitIdsJson: string): Promise<void> {
        const sender = await requireCaller(ctx, 'MANUFACTURER', 'DISTRIBUTOR');
        const route = ROUTES[sender.role]!;
        checkId(shipmentId, 'shipmentId');
        checkMspId(toMsp, 'toMsp');
        const unitIds = parseList(unitIdsJson, 'unitIdsJson').map(checkUnitId);
        checkNoRepeats(unitIds, 'unitIdsJson');
        if (await find(ctx, 'SHIP', shipmentId)) {
            fail('ALREADY_EXISTS', `shipment ${shipmentId} already exists`);
        }
        const receiver = await load<Organisation>(ctx, 'ORG', toMsp);
        if (receiver.role !== route.receiver) {
            fail('INVALID_ROUTE', `a ${sender.role} cannot ship to a ${receiver.role}`);
        }
        if (receiver.status !== 'APPROVED') {
            fail('ORG_NOT_APPROVED', `${toMsp} is ${receiver.status}`);
        }
        const units = await loadUnits(ctx, unitIds);
        for (const unit of units) {
            if (unit.ownerMsp !== sender.mspId) {
                fail('NOT_OWNER', `${sender.mspId} does not own unit ${unit.unitId}`);
            }
            if (unit.status !== route.holds) {
                fail('INVALID_STATE', `unit ${unit.unitId} is ${unit.status}`);
            }
        }
        await refuseRecalled(ctx, units);

        for (const unit of units) {
            await save<Unit>(ctx, 'UNIT', unit.unitId, { ...unit, status: 'IN_TRANSIT', currentShipmentId: shipmentId });
        }
        const shipment: Shipment = { shipmentId, fromMsp: sender.mspId, toMsp, unitIds, status: 'OPEN', reasonHash: '' };
        await save<Shipment>(ctx, 'SHIP', shipmentId, shipment);
        announce(ctx, 'ShipmentCreated', shipment);
    }

    // Accepting is allowed if the sender was suspended after dispatch: suspension stops new
    // trade, but these goods are already on the way.
    @Transaction()
    async AcceptShipment(ctx: Context, shipmentId: string): Promise<void> {
        const shipment = await loadForReceiver(ctx, shipmentId);
        const units = await loadUnits(ctx, shipment.unitIds);
        await refuseRecalled(ctx, units);

        const { arrives } = ROUTES[ROLE_BY_MSP[shipment.fromMsp]]!;
        for (const unit of units) {
            await save<Unit>(ctx, 'UNIT', unit.unitId, { ...unit, ownerMsp: shipment.toMsp, status: arrives, currentShipmentId: '' });
        }
        await save<Shipment>(ctx, 'SHIP', shipmentId, { ...shipment, status: 'ACCEPTED' });
        announce(ctx, 'ShipmentAccepted', shipment);
    }

    // Allowed for recalled batches, so that the units are not stuck in transit.
    @Transaction()
    async RejectShipment(ctx: Context, shipmentId: string, reasonHash: string): Promise<void> {
        const shipment = await loadForReceiver(ctx, shipmentId);
        await returnUnits(ctx, shipment, 'REJECTED', reasonHash);
        announce(ctx, 'ShipmentRejected', shipment);
    }

    // Frees the units when the receiver is suspended or silent. Recalls do not block it either.
    @Transaction()
    async CancelShipment(ctx: Context, shipmentId: string, reasonHash: string): Promise<void> {
        const { mspId } = await requireCaller(ctx, 'MANUFACTURER', 'DISTRIBUTOR');
        checkId(shipmentId, 'shipmentId');
        const shipment = await load<Shipment>(ctx, 'SHIP', shipmentId);
        if (shipment.fromMsp !== mspId) {
            fail('UNAUTHORISED', `${mspId} is not the sender of shipment ${shipmentId}`);
        }
        checkOpen(shipment);
        await returnUnits(ctx, shipment, 'CANCELLED', reasonHash);
        announce(ctx, 'ShipmentCancelled', shipment);
    }

    // The stored record, for comparing other copies of the data with the ledger.
    @Transaction(false)
    @Returns('string')
    async GetShipment(ctx: Context, shipmentId: string): Promise<string> {
        await requireCaller(ctx, ...ALL_ROLES);
        checkId(shipmentId, 'shipmentId');
        return JSON.stringify(await load<Shipment>(ctx, 'SHIP', shipmentId));
    }
}
