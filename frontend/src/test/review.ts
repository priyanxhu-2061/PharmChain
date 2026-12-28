// Alerts, checks and cases as the API gives them, for the tests of the regulator's pages.
import type { Schemas } from '../api/client';
import { code } from './trade';

export const ME = 'regulator@medishield.example'; // person('REGULATOR') in fakeApi.ts

export const alerted = (number: number, more: Partial<Schemas['AlertedPackOut']> = {}): Schemas['AlertedPackOut'] => ({
    unitCode: code(number), medicineCode: 'PCM-500', brandName: 'Demo Paracetamol', strength: '500 mg', batchNo: 'DEMO-001',
    severity: 'HIGH', rules: ['R1'], anomalyScore: 0.7149, firstSeenAt: '2026-12-27T08:00:00Z', lastSeenAt: '2026-12-28T10:42:00Z',
    caseOpen: false, ...more,
});

export const alert = (more: Partial<Schemas['AlertOut']> = {}): Schemas['AlertOut'] => ({
    rule: 'R1', severity: 'HIGH', evidence: { already_used: 1 }, anomalyScore: 0.7149, times: 1,
    firstSeenAt: '2026-12-28T10:42:00Z', lastSeenAt: '2026-12-28T10:42:00Z', caseId: null, ...more,
});

export const seenCheck = (more: Partial<Schemas['PackCheckOut']> = {}): Schemas['PackCheckOut'] => ({
    checkedAt: '2026-12-28T10:42:00Z', device: 'Device B', stage: 'REDEEM', codeResult: 'RIGHT', result: 'ALREADY_USED', reference: 'K7QM2XPA', ...more,
});

export const openCase = (more: Partial<Schemas['CaseOut']> = {}): Schemas['CaseOut'] => ({
    id: 'case-1', unitCode: code(1), brandName: 'Demo Paracetamol', batchNo: 'DEMO-001', status: 'OPEN', openedBy: ME,
    openedAt: '2026-12-28T11:00:00Z', decision: null, notes: null, closedBy: null, closedAt: null, ...more,
});
export const closedCase = (more: Partial<Schemas['CaseOut']> = {}): Schemas['CaseOut'] => openCase({
    status: 'CLOSED', decision: 'NO_COPY_FOUND', notes: 'The pharmacy scanned it twice.', closedBy: ME, closedAt: '2026-12-28T12:00:00Z', ...more,
});

export const examined = (more: Partial<Schemas['ExaminedPackOut']> = {}): Schemas['ExaminedPackOut'] => ({
    unitCode: code(1), medicineCode: 'PCM-500', brandName: 'Demo Paracetamol', strength: '500 mg', batchNo: 'DEMO-001', batchId: 'batch-1',
    genericName: 'Paracetamol', dosageForm: 'tablet', expiryDate: '2099-01-01', manufacturerMsp: 'MANUFACTURERMSP', onLedger: true,
    sale: { pharmacyMsp: 'PHARMACYMSP', soldAt: '2026-12-27T09:00:00Z' }, usedAt: '2026-12-27T09:30:00Z', openAlerts: [alert()], settledAlerts: [],
    checks: [
        seenCheck(),
        seenCheck({ checkedAt: '2026-12-27T09:30:00Z', device: 'Device A', result: 'PASSED', reference: 'ABCD2345' }),
    ],
    moreChecks: false, cases: [], ...more,
});
