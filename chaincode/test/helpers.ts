// Test helpers shared by the contract suites.
import { deepStrictEqual, rejects, strictEqual } from 'node:assert';
import type { Batch } from '../src/model';
import { find, save } from '../src/support';
import type { FakeLedger } from './fake';

// Each test makes a new ledger, so the helpers ask for the current one when they run.
export function ledgerHelpers(current: () => FakeLedger) {
    const lastEvent = () => {
        const event = current().events.at(-1);
        return [event?.name, JSON.parse(String(event?.payload))];
    };
    // Writes the flag straight to the ledger.
    const setRecall = async (recallStatus: Batch['recallStatus'], batchId = 'batch-001') => {
        const ledger = current();
        const stored = await ledger.run('RegulatorMSP', c => find<Batch>(c, 'BATCH', batchId));
        await ledger.run('RegulatorMSP', c => save(c, 'BATCH', batchId, { ...stored, recallStatus }));
    };
    // A refused transaction must leave the ledger and its events untouched.
    const refused = async (action: () => Promise<unknown>, error: RegExp, message?: string) => {
        const ledger = current();
        const state = new Map(ledger.state);
        const events = ledger.events.length;
        await rejects(action(), error, message);
        deepStrictEqual(ledger.state, state);
        strictEqual(ledger.events.length, events);
    };
    return { lastEvent, setRecall, refused };
}
