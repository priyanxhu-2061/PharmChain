// A label, a pack and answers of the API, for the tests of this page.
import type { Check } from './ask';

export const label = (number = 1) => `${btoa(`{"u":"UNIT-${number}"}`).replace(/=+$/, '')}.${'A'.repeat(86)}`;

export const pack: NonNullable<Check['pack']> = {
    brandName: 'Demo Paracetamol', genericName: 'Paracetamol', strength: '500 mg', dosageForm: 'tablet', batchNo: 'DEMO-001',
    manufactureDate: '2026-01-01', expiryDate: '2028-01-31', manufacturer: 'Himal Medicines',
};

export const check = (result: Check['result'], more: Partial<Check> = {}): Check => ({
    result, pack, expired: false, recallRequested: false, reference: 'K7QM2XPA', checkedAt: '2026-12-27T08:20:00Z', firstUsedAt: null, unusualActivity: false, ...more,
});
export const told = (result: Check['result'], more: Partial<Check> = {}) =>
    ({ status: result === 'WAITING' ? 202 : 200, json: check(result, more) });
