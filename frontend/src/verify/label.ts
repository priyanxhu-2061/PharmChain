// "<content>.<signature>" in base64url. A signature of 64 bytes has 86 characters.
const FORM = /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{86}$/;
const MAX_LENGTH = 1000;
const IDENTIFIER = /^[A-Za-z0-9-]{1,64}$/;
const SIGNED_WITH = { name: 'ECDSA', namedCurve: 'P-256', hash: 'SHA-256' };

// What is printed. As in backend/app/core/labels.py.
export interface Label {
    batchNo: string;
    expiryDate: string;
    medicineCode: string;
    // Of the manufacturer that is said to have signed it.
    mspId: string;
    unitCode: string;
}

const hasForm = (text: string) => text.length <= MAX_LENGTH && FORM.test(text);

// The label in a scanned text: what stands after "#" in any address, because the computer may have had
// another one when the label was printed. The address itself is never opened. This looks at the form
// only: the server says whether the label is right.
export function labelFrom(text: string): string | null {
    // Without a "#" this is the whole text.
    const label = text.slice(text.indexOf('#') + 1);
    return hasForm(label) ? label : null;
}

const bytesOf = (base64: string) => Uint8Array.from(atob(base64), letter => letter.charCodeAt(0));
const parts = (label: string) => label.replaceAll('-', '+').replaceAll('_', '/').split('.').map(bytesOf);

// What the label says, or null if it is no label. It may still be forged: see signedBy().
export function readLabel(text: string): Label | null {
    if (!hasForm(text)) {
        return null;
    }
    try {
        const written = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(parts(text)[0]);
        const { b, e, m, o, u } = JSON.parse(written) as Record<string, unknown>;
        // The gateway writes a label in one way only (gateway/src/labels.ts). So this also refuses any
        // other field or version, and 1.0, which JavaScript cannot tell from 1 once it is read.
        if (written !== JSON.stringify({ b, e, m, o, u, v: 1 })) {
            return null;
        }
        if (typeof b !== 'string' || typeof e !== 'string' || typeof m !== 'string' || typeof o !== 'string' || typeof u !== 'string') {
            return null;
        }
        return IDENTIFIER.test(o) && IDENTIFIER.test(u) ? { batchNo: b, expiryDate: e, medicineCode: m, mspId: o, unitCode: u } : null;
    } catch {
        return null;
    }
}

// Whether a label of the right form was signed with the key that belongs to this public one (PEM).
// Fails if the key cannot be used.
export async function signedBy(label: string, publicKey: string): Promise<boolean> {
    const [content, signature] = parts(label);
    const key = await crypto.subtle.importKey('spki', bytesOf(publicKey.replace(/-----[^-]+-----|\s/g, '')), SIGNED_WITH, false, ['verify']);
    return crypto.subtle.verify(SIGNED_WITH, key, signature, content);
}
