// The list that is kept for a check without a connection: the keys of the manufacturers and the
// recalled batches (backend: verification.offline_bundle). Used by the page and by the service worker.
import type { components } from '../../api/schema';

export type Bundle = components['schemas']['OfflineBundle'];

export const BUNDLE_PATH = '/api/v1/verify/offline-bundle';

const hasTexts = (value: unknown, names: string[]) =>
    typeof value === 'object' && value !== null && names.every(name => {
        const text = (value as Record<string, unknown>)[name];
        return typeof text === 'string' && text !== '';
    });
const isListOf = (value: unknown, names: string[]) => Array.isArray(value) && value.every(each => hasTexts(each, names));

// Null if anything is missing: a shorter list would look complete.
export function readBundle(text: string): Bundle | null {
    try {
        const read = JSON.parse(text) as Bundle;
        const complete = hasTexts(read, ['generatedAt']) && !Number.isNaN(Date.parse(read.generatedAt))
            && isListOf(read.manufacturers, ['mspId', 'name', 'labelPublicKey'])
            && isListOf(read.recalledBatches, ['mspId', 'medicineCode', 'batchNo']);
        return complete ? read : null;
    } catch {
        return null;
    }
}

// Asks the service worker, which gives the newest list, or else the one that it has kept.
export async function askBundle(limitMs: number): Promise<Bundle | null> {
    const answer = await fetch(BUNDLE_PATH, { credentials: 'omit', signal: AbortSignal.timeout(limitMs) });
    return readBundle(await answer.text());
}
