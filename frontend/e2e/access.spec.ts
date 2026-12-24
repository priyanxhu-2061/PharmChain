// Who may open which page, and what every page keeps to. The pages only hide what the API refuses;
// the API's own rules have their tests in backend/tests.
import type { Page } from '@playwright/test';
import { type Role, ROLES } from './support/accounts';
import { faultsOf } from './support/checkPage';
import { askForRecall, handOver, makeBatch } from './support/prepare';
import { expect, test } from './support/test';

// Written down here once more, on purpose: a mistake in src/pages.tsx must not hide itself.
const ONLY: Record<string, Role[]> = {
    '/medicines': ['MANUFACTURER'],
    '/batches': ['MANUFACTURER', 'REGULATOR'],
    '/sales': ['PHARMACY'],
};
const FOR_ALL = ['/stock', '/shipments', '/recalls', '/packs', '/organisations', '/users'];
const FIRST_PAGE: Record<Role, string> = { MANUFACTURER: 'Medicines', DISTRIBUTOR: 'Stock', PHARMACY: 'Stock', REGULATOR: 'Batches' };
const ANY_ID = '00000000-0000-4000-8000-000000000000';

for (const role of ROLES) {
    test(`${role.toLowerCase()}: the menu has the pages of this role only, and the others send away`, async ({ office }) => {
        const page = await office.enter(role);
        const own = Object.keys(ONLY).filter(path => ONLY[path].includes(role));
        const links = page.getByRole('navigation', { name: 'Pages' }).getByRole('link');
        const paths = await links.evaluateAll(all => all.map(link => link.getAttribute('href')!));
        expect(paths.sort()).toEqual([...own, ...FOR_ALL].sort());

        const others = Object.keys(ONLY).filter(path => !own.includes(path)).flatMap(path => path === '/batches' ? [path, `${path}/${ANY_ID}`] : [path]);
        for (const path of others) {
            await page.goto(path);
            await expect(page.getByRole('heading', { name: 'This page is not for your account' }), path).toBeVisible();
        }
        await page.getByRole('link', { name: 'Go to your first page' }).click();
        await expect(page.getByRole('heading', { level: 1, name: FIRST_PAGE[role] })).toBeVisible();
    });
}

// Opens a page, waits until it has its data, and looks at it. Then the same with each window that
// one of its buttons opens.
async function look(page: Page, role: Role, path: string, heading: string | RegExp, windows: string[]): Promise<string[]> {
    const name = `${role.toLowerCase()}, ${path.split('?')[0]}`;
    await page.goto(path);
    await expect(page.getByRole('heading', { level: 1, name: heading }), name).toBeVisible();
    await expect(page.getByText('Loading', { exact: true }), name).toHaveCount(0);
    const faults = await faultsOf(page, name);
    for (const button of windows) {
        await page.getByRole('main').getByRole('button', { name: button, exact: true }).first().click();
        await expect(page.getByRole('dialog'), `${name}, ${button}`).toBeVisible();
        await expect(page.getByText('Loading', { exact: true }), `${name}, ${button}`).toHaveCount(0);
        faults.push(...await faultsOf(page, `${name}, ${button}`));
        await page.keyboard.press('Escape');
        await expect(page.getByRole('dialog'), `${name}, ${button}`).toHaveCount(0);
    }
    return faults;
}

test('every page passes axe and has no sideways scroll at 375, 768, 1024 and 1440 px', async ({ office }) => {
    const [maker, carrier, seller, regulator] = await Promise.all(ROLES.map(role => office.enter(role)));
    // One pack for each holder, and one on its way.
    const { batchId, name, packs: [atMaker, atCarrier, atSeller] } = await makeBatch(maker, 3);
    const shipment = await handOver(maker, carrier, 'DistributorMSP', [atCarrier, atSeller]);
    const onward = await handOver(carrier, seller, 'PharmacyMSP', [atSeller]);
    const recall = await askForRecall(maker, batchId);

    const stock = `/stock?batch_id=${batchId}`;
    const [batch, theShipment, theRecall] = [`Batch ${name}`, /^Shipment /, `Recall of batch ${name}`];
    type Visit = [path: string, heading: string | RegExp, windows?: string[]];
    const shared: Visit[] = [
        [stock, 'Stock'], ['/shipments', 'Shipments'], ['/recalls', 'Recalls'], ['/packs', 'Pack history'],
        ['/organisations', 'Organisations'], ['/users', 'Users', ['Add user']],
    ];
    const visits: [Page, Role, Visit[]][] = [
        [maker, 'MANUFACTURER', [
            ['/medicines', 'Medicines', ['Add medicine']], ['/batches', 'Batches', ['Register batch']], [`/batches/${batchId}`, batch, ['Make packs']],
            [`/shipments/${shipment}`, theShipment], ['/recalls', 'Recalls', ['Ask for a recall']], [`/recalls/${recall}`, theRecall], [`/packs/${atMaker}`, 'Pack history'],
        ]],
        [carrier, 'DISTRIBUTOR', [['/shipments?direction=out', 'Shipments'], [`/shipments/${onward}`, theShipment], [`/packs/${atCarrier}`, 'Pack history']]],
        [seller, 'PHARMACY', [['/sales', 'Sales'], [`/shipments/${onward}`, theShipment], [`/packs/${atSeller}`, 'Pack history']]],
        [regulator, 'REGULATOR', [
            ['/batches', 'Batches'], [`/batches/${batchId}`, batch], [`/shipments/${shipment}`, theShipment],
            [`/recalls/${recall}`, theRecall, ['Approve recall', 'Reject']], [`/packs/${atSeller}`, 'Pack history'],
        ]],
    ];
    const faults = await Promise.all(visits.map(async ([page, role, own]) => {
        const found: string[] = [];
        for (const [path, heading, windows = []] of [...shared, ...own]) {
            found.push(...await look(page, role, path, heading, windows));
        }
        return found;
    }));
    expect(faults.flat()).toEqual([]);
});

test('a window keeps the keyboard inside, closes with Escape and gives the focus back', async ({ office }) => {
    const page = await office.enter('MANUFACTURER');
    const isInWindow = () => page.evaluate(() => !!document.activeElement?.closest('dialog:modal'));
    async function tryOut(opener: ReturnType<Page['getByRole']>, stops: number) {
        await opener.focus();
        await page.keyboard.press('Enter');
        await expect(page.getByRole('dialog')).toBeVisible();
        expect(await isInWindow(), 'the window is modal and has the focus').toBe(true);
        for (let at = 0; at < stops; at++) {
            await page.keyboard.press('Tab');
            // Between the last stop and the first, the focus is on the browser's own controls.
            expect(await page.evaluate(() => document.activeElement === document.body || !!document.activeElement?.closest('dialog:modal')), 'the focus never reaches the page behind').toBe(true);
        }
        await page.keyboard.press('Escape');
        await expect(page.getByRole('dialog')).toHaveCount(0);
        await expect(opener).toBeFocused();
    }
    await tryOut(page.getByRole('button', { name: 'Add medicine' }), 20);
    await page.setViewportSize({ width: 375, height: 812 });
    await tryOut(page.getByRole('button', { name: 'Open menu' }), 20);
});

// The first of docs/label-vectors.json: made for tests, with a key that nobody has kept.
const FRAGMENT = '{"b":"PCM-2026-001","e":"2028-11-30","m":"PCM500","o":"ManufacturerMSP","u":"MFRGGZDFMZTWQ2LKNNWG23TPOA","v":1}';

test('the address of a QR code says that checking is not available yet, and sends nothing', async ({ office }) => {
    const page = await office.outside();
    const sent: string[] = [];
    page.on('request', request => sent.push(`${request.method()} ${new URL(request.url()).pathname}`));
    await page.goto(`/verify#${Buffer.from(FRAGMENT).toString('base64url')}.${'A'.repeat(86)}`);
    await expect(page.getByRole('heading', { name: 'Checking packs is not available yet' })).toBeVisible();
    await expect(page.getByText('Nothing was checked now, and nothing was sent.')).toBeVisible();
    await page.waitForLoadState('networkidle');
    // The page itself and its built files.
    expect(sent.filter(request => !/^GET \/(verify$|assets\/)/.test(request))).toEqual([]);
    expect(sent).toContain('GET /verify');
    expect(await faultsOf(page, '/verify')).toEqual([]);
});

test('the page for signing in passes the same checks', async ({ office }) => {
    const page = await office.outside();
    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
    expect(await faultsOf(page, 'sign in')).toEqual([]);
});
