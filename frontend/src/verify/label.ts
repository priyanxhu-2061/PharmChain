// "<content>.<signature>" in base64url. A signature of 64 bytes has 86 characters. Only the server
// can say whether the label is right (backend/app/core/labels.py).
const FORM = /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{86}$/;
const MAX_LENGTH = 1000;

// The label in a scanned text: what stands after "#" in any address, because the computer may have had
// another one when the label was printed. The address itself is never opened.
export function labelFrom(text: string): string | null {
    // Without a "#" this is the whole text.
    const label = text.slice(text.indexOf('#') + 1);
    return label.length <= MAX_LENGTH && FORM.test(label) ? label : null;
}
