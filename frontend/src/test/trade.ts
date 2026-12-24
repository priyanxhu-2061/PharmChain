// Packs, shipments and organisations as the API gives them, for the tests of the pages.
import type { Schemas } from '../api/client';

// A valid unit ID for each number.
export const code = (number: number) => `PACK${[...number.toString().padStart(22, '0')].map(digit => 'ABCDEFGHIJ'[Number(digit)]).join('')}`;

export const pack = (number: number, more: Partial<Schemas['UnitOut']> = {}): Schemas['UnitOut'] => ({
    unitCode: code(number), batchId: 'batch-1', medicineCode: 'PCM-500', brandName: 'Demo Paracetamol', batchNo: 'DEMO-001',
    expiryDate: '2099-01-01', ownerMsp: 'MANUFACTURERMSP', status: 'REGISTERED', pending: false, syncedAt: '2026-12-24T08:00:00Z',
    recalled: false, ...more,
});

export const shipment = (more: Partial<Schemas['ShipmentDetailOut']> = {}): Schemas['ShipmentDetailOut'] => ({
    id: '3f2a9c1b-0000-4000-8000-000000000001', fromMsp: 'MANUFACTURERMSP', toMsp: 'DISTRIBUTORMSP', status: 'OPEN', pending: false,
    note: null, decisionReason: null, createdAt: '2026-12-24T08:00:00Z', decidedAt: null, unitCodes: [code(1), code(2)], ...more,
});

export const organisations = (ledgerStatus: string | null = 'APPROVED'): Schemas['OrganisationOut'][] =>
    ['DISTRIBUTOR', 'MANUFACTURER', 'PHARMACY', 'REGULATOR'].map(role =>
        ({ id: `org-${role}`, name: `${role.toLowerCase()} company`, mspId: `${role}MSP`, role, ledgerStatus }));
