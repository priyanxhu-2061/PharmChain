// The secret by which the server knows this device again. The server keeps only its hash.
const PLACE = 'medishield-device';
const FORM = /^[A-Za-z0-9_-]{43}$/;

export interface Device {
    secret: string;
    // False if the browser stores nothing: the secret is then gone when the page is closed.
    kept: boolean;
}

// For a browser that stores nothing, or that loses it while the page is open.
let inMemory: string | undefined;

function stored(): string | undefined {
    const value = localStorage.getItem(PLACE);
    return value !== null && FORM.test(value) ? value : undefined;
}

const newSecret = () =>
    btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(32)))).replaceAll('+', '-').replaceAll('/', '_').replace('=', '');

export function device(): Device {
    // Even naming localStorage is an error where storage is refused.
    try {
        inMemory = stored() ?? inMemory ?? newSecret();
        localStorage.setItem(PLACE, inMemory);
        return { secret: inMemory, kept: stored() === inMemory };
    } catch {
        inMemory ??= newSecret();
        return { secret: inMemory, kept: false };
    }
}
