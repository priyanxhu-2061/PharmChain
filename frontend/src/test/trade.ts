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

export const sale = (number: number, more: Partial<Schemas['SaleOut']> = {}): Schemas['SaleOut'] => ({
    unitCode: code(number), medicineCode: 'PCM-500', brandName: 'Demo Paracetamol', batchNo: 'DEMO-001', soldAt: '2026-12-24T08:00:00Z',
    pending: false, ...more,
});

export const recall = (more: Partial<Schemas['RecallOut']> = {}): Schemas['RecallOut'] => ({
    id: '7c1d5e2f-0000-4000-8000-000000000001', batchId: 'batch-1', requestedBy: 'MANUFACTURERMSP', status: 'OPEN', pending: false,
    medicineCode: 'PCM-500', brandName: 'Demo Paracetamol', batchNo: 'DEMO-001', reason: 'wrong strength printed', decisionReason: null,
    requestedAt: '2026-12-24T08:00:00Z', decidedAt: null, ...more,
});

export const member = (name: string, more: Partial<Schemas['UserOut']> = {}): Schemas['UserOut'] => ({
    id: `id-${name}`, email: `${name}@medishield.example`, organisationId: 'org-PHARMACY', mspId: 'PHARMACYMSP', role: 'PHARMACY',
    isAdmin: false, isActive: true, ...more,
});
