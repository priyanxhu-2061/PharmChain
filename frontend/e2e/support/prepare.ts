// Packs at the places where a test needs them, made through the API: the way there is the subject of
// path.spec.ts.
import type { Page } from '@playwright/test';
import { type Label, newName } from './steps';

// Sends one request with the session of this page. "wanted": the one field of the answer that is
// needed. The rest never leaves the browser.
async function send<T>(page: Page, path: string, body: unknown, wanted: string): Promise<T> {
    const { status, value } = await page.evaluate(async ({ path, body, wanted }) => {
        const { csrfToken } = await (await fetch('/api/v1/auth/me')).json();
        const answer = await fetch(`/api/v1${path}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken, 'Idempotency-Key': crypto.randomUUID() },
            body: body === undefined ? undefined : JSON.stringify(body),
        });
        return { status: answer.status, value: (await answer.json())[wanted] };
    }, { path, body, wanted });
    // 202: the ledger did not answer in time.
    if (![200, 201].includes(status)) {
        throw new Error(`POST ${path} was answered with ${status}`);
    }
    return value;
}

async function register(maker: Page) {
    const name = newName();
    const medicineId = await send<string>(maker, '/medicines', { code: name, brandName: `Example ${name}`, genericName: 'paracetamol', strength: '500 mg', dosageForm: 'tablet' }, 'id');
    const batchId = await send<string>(maker, '/batches', { medicineId, batchNo: name, manufactureDate: '2026-01-01', expiryDate: '2099-12-12' }, 'id');
    return { name, batchId };
}

export async function makeBatch(maker: Page, count: number) {
    const batch = await register(maker);
    return { ...batch, packs: await send<string[]>(maker, `/batches/${batch.batchId}/units`, { count }, 'unitCodes') };
}

// The same with the labels, for a test that uses a scratch code. From here on no error may quote them:
// see quietly().
export async function makeLabels(maker: Page, count: number) {
    const batch = await register(maker);
    return { ...batch, labels: await send<Label[]>(maker, `/batches/${batch.batchId}/units`, { count }, 'labels') };
}

// Makes a shipment that nobody has answered yet.
export const ship = (sender: Page, toMsp: string, unitCodes: string[]) => send<string>(sender, '/shipments', { toMsp, unitCodes }, 'id');

export async function handOver(sender: Page, receiver: Page, toMsp: string, unitCodes: string[]) {
    const id = await ship(sender, toMsp, unitCodes);
    await send(receiver, `/shipments/${id}/accept`, undefined, 'id');
    return id;
}

export const sell = (seller: Page, unitCode: string) => send<string>(seller, '/sales', { unitCode }, 'id');
export const askForRecall = (page: Page, batchId: string) => send<string>(page, '/recalls', { batchId, reason: 'A test of the pages' }, 'id');
export const approveRecall = (regulator: Page, id: string) => send<string>(regulator, `/recalls/${id}/approve`, undefined, 'id');

export const openCase = (regulator: Page, unitCode: string) => send<string>(regulator, '/investigations', { unitCode }, 'id');
export const closeCase = (regulator: Page, id: string) =>
    send<string>(regulator, `/investigations/${id}/close`, { decision: 'NO_COPY_FOUND', notes: 'A test of the pages' }, 'id');
// So that a test leaves no pack in the regulator's list of alerts.
export const settle = async (regulator: Page, unitCode: string) => closeCase(regulator, await openCase(regulator, unitCode));

// A pack that the pharmacy has sold, with its label.
export async function sellNewPack([maker, carrier, seller]: Page[]) {
    const { name, labels: [label] } = await makeLabels(maker, 1);
    await handOver(maker, carrier, 'DistributorMSP', [label.unitCode]);
    await handOver(carrier, seller, 'PharmacyMSP', [label.unitCode]);
    await sell(seller, label.unitCode);
    return { name, label };
}

// The next two change what a page reads, not the server. So the windows that need such rows can be seen
// on every installation, and nobody is suspended.
type Row = Record<string, unknown>;
const change = (page: Page, path: string, edit: (rows: Row[]) => Row[]) => page.route(url => url.pathname === `/api/v1${path}`, async route => {
    if (route.request().method() !== 'GET') {
        return route.fallback();
    }
    const response = await route.fetch();
    return route.fulfill({ response, json: edit(await response.json()) });
});

export const INVENTED = { active: 'active@invented.example', deactivated: 'deactivated@invented.example' };
export const inventUsers = (page: Page) => change(page, '/users', rows => [...rows,
    { ...rows[0], id: '00000000-0000-4000-8000-000000000001', email: INVENTED.active, isActive: true, isAdmin: true },
    { ...rows[0], id: '00000000-0000-4000-8000-000000000002', email: INVENTED.deactivated, isActive: false, isAdmin: false },
]);
export const inventSuspendedPharmacy = (page: Page) => change(page, '/organisations', rows =>
    rows.map(row => row.role === 'PHARMACY' ? { ...row, ledgerStatus: 'SUSPENDED' } : row));
