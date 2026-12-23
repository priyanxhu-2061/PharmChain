// The only contract functions this gateway will call, with their arguments in contract order.
import { ApiError } from './errors';

export interface Operation {
    contract: string;
    args: string[];
    kind: 'submit' | 'evaluate';
}

const submit = (contract: string, ...args: string[]): Operation => ({ contract, args, kind: 'submit' });
const evaluate = (contract: string, ...args: string[]): Operation => ({ contract, args, kind: 'evaluate' });

export const OPERATIONS: Record<string, Operation> = {
    InitLedger: submit('OrganisationContract', 'labelPublicKey'),
    RegisterOrganisation: submit('OrganisationContract', 'role', 'labelPublicKey'),
    ApproveOrganisation: submit('OrganisationContract', 'mspId'),
    SuspendOrganisation: submit('OrganisationContract', 'mspId'),
    SetLabelKey: submit('OrganisationContract', 'labelPublicKey'),
    GetOrganisation: evaluate('OrganisationContract', 'mspId'),

    RegisterMedicineBatch: submit('MedicineContract', 'batchId', 'dataHash', 'expiryDate'),
    RegisterMedicineUnits: submit('MedicineContract', 'batchId', 'unitsJson'),
    GetBatch: evaluate('MedicineContract', 'batchId'),

    TransferMedicine: submit('ShipmentContract', 'shipmentId', 'toMsp', 'unitIdsJson'),
    AcceptShipment: submit('ShipmentContract', 'shipmentId'),
    RejectShipment: submit('ShipmentContract', 'shipmentId', 'reasonHash'),
    CancelShipment: submit('ShipmentContract', 'shipmentId', 'reasonHash'),
    GetShipment: evaluate('ShipmentContract', 'shipmentId'),

    RecordSale: submit('VerificationContract', 'unitId'),
    RedeemUnit: submit('VerificationContract', 'unitId'),
    VerifyMedicine: evaluate('VerificationContract', 'unitId'),
    GetMedicineHistory: evaluate('VerificationContract', 'unitId'),

    RequestRecall: submit('RecallContract', 'recallId', 'batchId', 'reasonHash'),
    ApproveRecall: submit('RecallContract', 'recallId'),
    RejectRecall: submit('RecallContract', 'recallId', 'reasonHash'),
    GetRecall: evaluate('RecallContract', 'recallId'),
};

// The two list arguments may be sent as real JSON arrays; the contract takes them as text.
const LISTS = ['unitsJson', 'unitIdsJson'];

export const invalidInput = (detail: string) => new ApiError(400, 'INVALID_INPUT', detail);

// Checks the request body and returns the values in the order the contract wants them.
export function buildArgs({ args }: Operation, body: unknown): string[] {
    const expected = `send a JSON object with exactly these fields: ${args.join(', ')}`;
    if (typeof body !== 'object' || body === null || Array.isArray(body)
        || Object.keys(body).length !== args.length) {
        throw invalidInput(expected);
    }
    return args.map(name => {
        if (!Object.hasOwn(body, name)) {
            throw invalidInput(expected);
        }
        const value = (body as Record<string, unknown>)[name];
        if (typeof value === 'string') {
            return value;
        }
        if (LISTS.includes(name) && Array.isArray(value)) {
            return JSON.stringify(value);
        }
        throw invalidInput(`${name} has the wrong type`);
    });
}
