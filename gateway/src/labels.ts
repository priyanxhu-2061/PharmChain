// Signs the labels of this organisation with its label key, which only this gateway holds.
// A signature shows who issued a label. It can be photocopied, and it proves nothing about
// the medicine in the pack.
import { createPrivateKey, createPublicKey, type KeyObject, sign } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { ApiError } from './errors';
import type { Ledger } from './fabric';
import { invalidInput, OPERATIONS } from './operations';

const FIELDS = ['unitId', 'medicineCode', 'batchNo', 'expiryDate'] as const;
export type Label = Record<(typeof FIELDS)[number], string>;

// The key is read once, at start. The message names the setting and nothing of the file.
export function loadLabelKey(path: string): KeyObject {
    let key: KeyObject | undefined;
    try {
        key = createPrivateKey(readFileSync(path));
    } catch {
        // Answered below, without the cause: it could quote the file.
    }
    if (key?.asymmetricKeyType !== 'ec' || key.asymmetricKeyDetails?.namedCurve !== 'prime256v1') {
        throw new Error('LABEL_KEY_PATH must name a readable, unencrypted P-256 private key');
    }
    return key;
}

// The canonical text that is signed: keys in order, no spaces, strings in Unicode NFC, as for
// integrity_hash in backend/app/core/hashing.py. docs/label-vectors.json fixes it.
export function labelPayload(mspId: string, { unitId, medicineCode, batchNo, expiryDate }: Label): string {
    const nfc = (text: string) => text.normalize('NFC');
    return JSON.stringify({
        b: nfc(batchNo), e: nfc(expiryDate), m: nfc(medicineCode), o: nfc(mspId), u: nfc(unitId), v: 1,
    });
}

// An object with exactly these fields.
const hasExactly = (value: unknown, fields: readonly string[]): value is Record<string, unknown> =>
    typeof value === 'object' && value !== null && !Array.isArray(value)
    && Object.keys(value).length === fields.length && fields.every(field => Object.hasOwn(value, field));

function readLabels(body: unknown): Label[] {
    const labels = hasExactly(body, ['labels']) ? body.labels : undefined;
    if (!Array.isArray(labels) || labels.length < 1 || labels.length > 100
        || !labels.every(label => hasExactly(label, FIELDS)
            && FIELDS.every(field => typeof label[field] === 'string' && label[field] !== ''))) {
        throw invalidInput(`send {"labels": [...]} with 1 to 100 objects of exactly: ${FIELDS.join(', ')}`);
    }
    return labels as Label[];
}

export function createLabels(mspId: string, key: KeyObject | undefined, ledger: Ledger) {
    const own = () => {
        if (!key) {
            throw new ApiError(409, 'NO_LABEL_KEY', 'this gateway has no label key');
        }
        return { key, publicKey: createPublicKey(key) };
    };

    // Only a match is remembered: the ledger takes a key once and never changes it.
    let matched = false;
    async function checkLedger(publicKey: KeyObject) {
        if (matched) {
            return;
        }
        const { result } = await ledger.run('GetOrganisation', OPERATIONS.GetOrganisation, [mspId]);
        const recorded = (result as { labelPublicKey?: string } | null)?.labelPublicKey;
        // Compares the keys, not the text, whose line endings may differ.
        try {
            matched = !!recorded && createPublicKey(recorded).equals(publicKey);
        } catch {
            matched = false;
        }
        if (!matched) {
            throw new ApiError(409, 'LABEL_KEY_MISMATCH',
                'the label key is not the one on the ledger; nothing was signed');
        }
    }

    return {
        publicKey: () => own().publicKey.export({ type: 'spki', format: 'pem' }).toString(),

        // Each answer is "<payload>.<signature>" in base64url, in the order of the request.
        async sign(body: unknown): Promise<string[]> {
            const labels = readLabels(body);
            const { key, publicKey } = own();
            await checkLedger(publicKey);
            return labels.map(label => {
                const payload = Buffer.from(labelPayload(mspId, label));
                // "ieee-p1363" is the 64-byte r||s form that browsers verify.
                const signature = sign('sha256', payload, { key, dsaEncoding: 'ieee-p1363' });
                return `${payload.toString('base64url')}.${signature.toString('base64url')}`;
            });
        },
    };
}
