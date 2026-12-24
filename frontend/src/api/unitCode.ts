// The unit ID of a pack: 128 bits in base32 (new_unit_code in backend/app/core/codes.py).
const UNIT_CODE = /^[A-Z2-7]{26}$/;
// Tested before the letters are made capitals: some others, such as "ı", become plain ones by that.
const TYPED_CODE = /^[A-Za-z2-7]{26}$/;
// <address>#<payload>.<signature>, both parts in base64url (gateway/src/labels.ts).
const QR_TEXT = /^\S*#([\w-]+)\.[\w-]+$/;

// The payload is JSON with short names; "u" is the unit ID.
function unitOf(payload: string): unknown {
    try {
        const bytes = Uint8Array.from(atob(payload.replaceAll('-', '+').replaceAll('_', '/')), character => character.charCodeAt(0));
        return JSON.parse(new TextDecoder().decode(bytes))?.u;
    } catch {
        return null;
    }
}

// The unit ID from what was typed or scanned: the ID in any case, with spaces or hyphens, or the
// whole text of the QR code. The signature is NOT checked, and no page may say that it is.
export function readUnitCode(text: string): string | null {
    const typed = text.replace(/[\s-]/g, '');
    if (TYPED_CODE.test(typed)) {
        return typed.toUpperCase();
    }
    const payload = QR_TEXT.exec(text.trim())?.[1];
    const unit = payload && unitOf(payload);
    return typeof unit === 'string' && UNIT_CODE.test(unit) ? unit : null;
}
