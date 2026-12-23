import { doesNotThrow, rejects, strictEqual, throws } from 'node:assert';
import { test } from 'node:test';
import { checkDate, checkHash, checkId, claimedDate, find, requireCaller, save } from '../src/support';
import { FakeLedger } from './fake';

test('requireCaller checks the record and role before the status', async () => {
    const ledger = new FakeLedger();
    const call = () => ledger.run('PharmacyMSP', c => requireCaller(c, 'PHARMACY'));
    await rejects(call(), /^Error: UNAUTHORISED/);
    await ledger.run('PharmacyMSP', c => save(c, 'ORG', 'PharmacyMSP',
        { mspId: 'PharmacyMSP', role: 'PHARMACY', status: 'PENDING', labelPublicKey: '' }));
    await rejects(call(), /^Error: ORG_NOT_APPROVED/);
    await rejects(ledger.run('PharmacyMSP', c => requireCaller(c, 'REGULATOR')), /^Error: UNAUTHORISED/);
});

test('stored JSON has sorted keys, so every peer writes the same bytes', async () => {
    const ledger = new FakeLedger();
    await ledger.run('RegulatorMSP', c => save(c, 'BATCH', 'batch-001', { b: 1, a: { d: 2, c: 3 } }));
    strictEqual(Buffer.from([...ledger.state.values()][0]).toString(), '{"a":{"c":3,"d":2},"b":1}');
});

test('IDs, hashes and dates are validated', () => {
    doesNotThrow(() => checkId('batch-001', 'batchId'));
    for (const id of ['short', 'x'.repeat(65), 'has space', 'batch-001\n']) {
        throws(() => checkId(id, 'batchId'), /^Error: INVALID_INPUT/);
    }
    doesNotThrow(() => checkHash('a'.repeat(64), 'dataHash'));
    for (const hash of ['a'.repeat(63), 'A'.repeat(64), 'g'.repeat(64)]) {
        throws(() => checkHash(hash, 'dataHash'), /^Error: INVALID_INPUT/);
    }
    doesNotThrow(() => checkDate('2028-02-29', 'expiryDate'));
    for (const date of ['2027-02-30', '2027-13-01', '2027-2-3', '2027-01-01T00:00:00Z']) {
        throws(() => checkDate(date, 'expiryDate'), /^Error: INVALID_INPUT/);
    }
});

test('the claimed date is the UTC date of the transaction', async () => {
    const ledger = new FakeLedger();
    ledger.now = new Date('2027-03-01T23:59:59.999Z');
    strictEqual(await ledger.run('RegulatorMSP', async c => claimedDate(c)), '2027-03-01');
});

// Contracts must not rely on reading back their own writes, so the fake must not allow it.
test('a read does not see a write from the same transaction', async () => {
    const ledger = new FakeLedger();
    const found = await ledger.run('RegulatorMSP', async c => {
        await save(c, 'BATCH', 'batch-001', {});
        return find(c, 'BATCH', 'batch-001');
    });
    strictEqual(found, undefined);
});
