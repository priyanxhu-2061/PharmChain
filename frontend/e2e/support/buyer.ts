// What a buyer does on the page of the check, and what that page may keep and send.
import { expect, type Page } from '@playwright/test';
import { quietly } from './accounts';
import type { Hand } from './hand';

export const title = (page: Page, name: string) => page.getByRole('heading', { level: 1, name, exact: true });
export const codeField = (page: Page) => page.getByLabel('Scratch code');

// The part of a label that its address carries behind the "#".
export const labelOf = ({ qrText }: { qrText: string }) => qrText.slice(qrText.indexOf('#') + 1);

// Opens the address of a label, as the phone's own camera app does. The page is loaded anew each time:
// where only what follows the "#" changes, a browser would not do that.
export const openLabel = (page: Page, label: string) => quietly('open the address of a label', async () => {
    await page.goto('about:blank');
    return page.goto(`/verify#${label}`);
});

// From the start of the page to the question for the code. The simulated camera shows the label.
export async function scanLabel(page: Page, hand: Hand) {
    await hand.press(page.getByRole('button', { name: 'Scan QR code' }));
    await expect(title(page, 'Enter the scratch code')).toBeVisible();
}

export const enterCode = (page: Page, hand: Hand, code: string, result: string) => quietly(`enter a scratch code and read "${result}"`, async () => {
    await hand.write(codeField(page), code);
    await hand.press(page.getByRole('button', { name: 'Check this pack' }));
    await expect(title(page, result)).toBeVisible();
});

// What a buyer can quote, as the result shows it: K7QM-2XPA.
export const referenceOf = (page: Page) => quietly('read the reference of a check', async () => {
    const text = await page.getByText(/^[2-9A-HJ-NP-Z]{4}-[2-9A-HJ-NP-Z]{4}$/).textContent();
    return text!;
});

// Of the right form, so that the server has to compare it.
export const wrongCode = (code: string) => code.slice(0, -1) + (code.endsWith('A') ? 'B' : 'A');

// With the hyphen as it is printed, and without, as the page sends it.
const formsOf = (code: string) => [code, code.replace('-', '')];

// The places in the browser where the page has left the code or the label, or the secret of this device
// outside its own place. Names only. "caches" is how many stores of files there are.
export const whatIsKept = (page: Page, code: string, label: string) => quietly('look at what the page keeps', () => page.evaluate(async ({ codes, label }) => {
    const PLACE = 'medishield-device';
    const device = localStorage.getItem(PLACE);
    const holds: [string, string][] = [
        ['the address', location.href], ['the title', document.title], ['a cookie', document.cookie],
        ['localStorage', JSON.stringify({ ...localStorage, [PLACE]: '' })], ['sessionStorage', JSON.stringify(sessionStorage)],
        ['the history of the browser', JSON.stringify(history.state)],
    ];
    const names = await caches.keys();
    for (const name of names) {
        const cache = await caches.open(name);
        for (const request of await cache.keys()) {
            const answer = await cache.match(request);
            holds.push([`the cache ${name}`, request.url + await answer!.text()]);
        }
    }
    const secrets = [...codes, label, ...(device ? [device] : [])].map(secret => secret.toUpperCase());
    return {
        found: holds.filter(([, text]) => secrets.some(secret => text.toUpperCase().includes(secret))).map(([place]) => place),
        localStorage: Object.keys(localStorage),
        databases: (await indexedDB.databases()).length,
        caches: names.length,
    };
}, { codes: formsOf(code), label }));

// Watches where the code goes from now on. Gives the ways it was sent, without the code.
export function watchCode(page: Page, code: string): () => string[] {
    const ways = new Set<string>();
    page.context().on('request', request => {
        const { pathname } = new URL(request.url());
        const inHeaders = JSON.stringify(request.headers());
        for (const form of formsOf(code)) {
            for (const [place, text] of [['address', decodeURIComponent(request.url())], ['headers', inHeaders], ['body', request.postData() ?? '']]) {
                if (text.includes(form)) {
                    // Not the path of an address that holds the code.
                    ways.add(place === 'address' ? 'in an address' : `${place} of ${request.method()} ${pathname}`);
                }
            }
        }
    });
    return () => [...ways];
}
