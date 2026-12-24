// A medicine, a batch and labels as the API gives them, for the tests of the pages.
import type { Schemas } from '../api/client';

export const medicine = (more: Partial<Schemas['MedicineOut']> = {}): Schemas['MedicineOut'] => ({
    id: 'medicine-1', manufacturerMsp: 'MANUFACTURERMSP', code: 'PCM-500', brandName: 'Demo Paracetamol',
    genericName: 'Paracetamol', strength: '500 mg', dosageForm: 'tablet', ...more,
});

export const batch = (more: Partial<Schemas['BatchOut']> = {}): Schemas['BatchOut'] => ({
    id: 'batch-1', medicineId: 'medicine-1', manufacturerMsp: 'MANUFACTURERMSP', medicineCode: 'PCM-500', brandName: 'Demo Paracetamol',
    batchNo: 'DEMO-001', manufactureDate: '2026-01-01', expiryDate: '2099-01-01', dataHash: 'hash', status: 'COMMITTED', txId: 'tx',
    recallStatus: 'NONE', pending: false, ...more,
});

// Invented codes of the real lengths.
export const labels = (count: number): Schemas['LabelOut'][] => Array.from({ length: count }, (_, at) => {
    const number = String(at).padStart(3, '2');
    return { unitCode: `UNIT${'A'.repeat(19)}${number}`, qrText: `https://localhost:5173/verify#payload${number}`, scratchCode: `SCR${number.slice(1)}-CODE2` };
});

export const group = (count: number, more: Partial<Schemas['UnitGroupOut']> = {}): Schemas['UnitGroupOut'] => ({
    groupId: 'group-1', status: 'COMMITTED', txId: 'tx', unitCodes: labels(count).map(({ unitCode }) => unitCode), labels: labels(count),
    message: null, ...more,
});
