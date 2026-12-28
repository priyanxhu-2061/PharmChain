// Who may open which page, and what every page keeps to. The pages only hide what the API refuses;
// the API's own rules have their tests in backend/tests.
import type { Page } from '@playwright/test';
import { type Role, ROLES } from './support/accounts';
import { faultsOf } from './support/checkPage';
import { askForRecall, closeCase, handOver, INVENTED, inventSuspendedPharmacy, inventUsers, makeBatch, openCase, ship } from './support/prepare';
import { showPackToSell } from './support/steps';
import { mouse } from './support/hand';
import { expect, test } from './support/test';

// Written down here once more, on purpose: a mistake in src/pages.tsx must not hide itself.
const ONLY: Record<string, Role[]> = {
    '/medicines': ['MANUFACTURER'],
    '/batches': ['MANUFACTURER', 'REGULATOR'],
    '/sales': ['PHARMACY'],
    '/alerts': ['REGULATOR'],
    '/cases': ['REGULATOR'],
};
// The page of one entry of these lists. No such batch or pack has to exist.
const ENTRY: Record<string, string> = { '/batches': '00000000-0000-4000-8000-000000000000', '/alerts': 'A'.repeat(26) };
const FOR_ALL = ['/stock', '/shipments', '/recalls', '/packs', '/organisations', '/users'];
const FIRST_PAGE: Record<Role, string> = { MANUFACTURER: 'Medicines', DISTRIBUTOR: 'Stock', PHARMACY: 'Stock', REGULATOR: 'Batches' };

for (const role of ROLES) {
    test(`${role.toLowerCase()}: the menu has the pages of this role only, and the others send away`, async ({ office }) => {
        const page = await office.enter(role);
        const own = Object.keys(ONLY).filter(path => ONLY[path].includes(role));
        const links = page.getByRole('navigation', { name: 'Pages' }).getByRole('link');
        const paths = await links.evaluateAll(all => all.map(link => link.getAttribute('href')!));
        expect(paths.sort()).toEqual([...own, ...FOR_ALL].sort());

        const others = Object.keys(ONLY).filter(path => !own.includes(path)).flatMap(path => ENTRY[path] ? [path, `${path}/${ENTRY[path]}`] : [path]);
        for (const path of others) {
            await page.goto(path);
            await expect(page.getByRole('heading', { name: 'This page is not for your account' }), path).toBeVisible();
        }
        await page.getByRole('link', { name: 'Go to your first page' }).click();
        await expect(page.getByRole('heading', { level: 1, name: FIRST_PAGE[role] })).toBeVisible();
    });
}

// Opens a page, waits until it has its data, and looks at it. Then the same with each window that
// one of its buttons opens. Nothing in them is sent. "first" is done before the page is looked at.
interface Visit {
    path: string;
    heading: string | RegExp;
    windows?: string[];
    first?: (page: Page) => Promise<void>;
}
async function look(page: Page, role: Role, { path, heading, windows = [], first }: Visit): Promise<string[]> {
    const name = `${role.toLowerCase()}, ${path.split('?')[0]}`;
    await page.goto(path);
    await expect(page.getByRole('heading', { level: 1, name: heading }), name).toBeVisible();
    await expect(page.getByText('Loading', { exact: true }), name).toHaveCount(0);
    await first?.(page);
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

// The menu of a narrow screen, on the page that is open.
async function lookAtMenu(page: Page, role: Role): Promise<string[]> {
    const before = page.viewportSize()!;
    await page.setViewportSize({ width: 375, height: 900 });
    await page.getByRole('button', { name: 'Open menu' }).click();
    await expect(page.getByRole('dialog', { name: 'Menu' })).toBeVisible();
    const faults = await faultsOf(page, `${role.toLowerCase()}, menu`, [375, 768]);
    await page.keyboard.press('Escape');
    await page.setViewportSize(before);
    return faults;
}

test('every page passes axe and has no sideways scroll at 375, 768, 1024 and 1440 px', async ({ office }) => {
    const [maker, carrier, seller, regulator] = await Promise.all(ROLES.map(role => office.enter(role)));
    // One pack for each holder, and one on its way.
    const { batchId, name, packs: [atMaker, atCarrier, atSeller, onItsWay] } = await makeBatch(maker, 4);
    const shipment = await handOver(maker, carrier, 'DistributorMSP', [atCarrier, atSeller]);
    const onward = await handOver(carrier, seller, 'PharmacyMSP', [atSeller]);
    const open = await ship(maker, 'DistributorMSP', [onItsWay]);
    const recall = await askForRecall(maker, batchId);
    await Promise.all([maker, carrier, seller, regulator].map(inventUsers));
    await inventSuspendedPharmacy(regulator);

    const stock = `/stock?batch_id=${batchId}`;
    const [batch, theShipment, theRecall] = [`Batch ${name}`, /^Shipment /, `Recall of batch ${name}`];
    const tickAll = (page: Page) => page.getByRole('checkbox', { name: 'Select all on this page' }).check();
    const userWindows = ['Add user', `New password: ${INVENTED.active}`, `Remove admin: ${INVENTED.active}`, `Deactivate: ${INVENTED.active}`,
        `Make admin: ${INVENTED.deactivated}`, `Activate: ${INVENTED.deactivated}`];
    const shared: Visit[] = [
        { path: '/shipments', heading: 'Shipments' }, { path: '/recalls', heading: 'Recalls' }, { path: '/packs', heading: 'Pack history' },
        { path: '/users', heading: 'Users', windows: userWindows },
    ];
    const visits: [Page, Role, Visit[]][] = [
        [maker, 'MANUFACTURER', [
            { path: '/medicines', heading: 'Medicines', windows: ['Add medicine'] },
            { path: '/batches', heading: 'Batches', windows: ['Register batch'] },
            { path: `/batches/${batchId}`, heading: batch, windows: ['Make packs'] },
            { path: stock, heading: 'Stock', first: tickAll, windows: ['Ship selected'] },
            { path: `/shipments/${open}`, heading: theShipment, windows: ['Cancel shipment'] },
            { path: '/recalls', heading: 'Recalls', windows: ['Ask for a recall'] },
            { path: `/recalls/${recall}`, heading: theRecall },
            { path: `/packs/${atMaker}`, heading: 'Pack history' },
            { path: '/organisations', heading: 'Organisations' },
        ]],
        [carrier, 'DISTRIBUTOR', [
            { path: stock, heading: 'Stock', first: tickAll, windows: ['Ship selected'] },
            { path: '/shipments?direction=out', heading: 'Shipments' },
            { path: `/shipments/${open}`, heading: theShipment, windows: ['Accept', 'Reject'] },
            { path: `/packs/${atCarrier}`, heading: 'Pack history' },
            { path: '/organisations', heading: 'Organisations' },
        ]],
        [seller, 'PHARMACY', [
            { path: stock, heading: 'Stock' },
            { path: '/sales', heading: 'Sales' },
            { path: '/sales', heading: 'Sales', first: page => showPackToSell(page, mouse, atSeller) },
            { path: `/shipments/${onward}`, heading: theShipment },
            { path: `/packs/${atSeller}`, heading: 'Pack history' },
            { path: '/organisations', heading: 'Organisations' },
        ]],
        [regulator, 'REGULATOR', [
            { path: '/batches', heading: 'Batches' }, { path: `/batches/${batchId}`, heading: batch },
            { path: stock, heading: 'Stock' }, { path: `/shipments/${shipment}`, heading: theShipment },
            { path: `/recalls/${recall}`, heading: theRecall, windows: ['Approve recall', 'Reject'] },
            { path: '/alerts', heading: 'Alerts' }, { path: '/cases', heading: 'Cases' },
            { path: `/alerts/${atSeller}`, heading: 'Checks of a pack', windows: ['Open a case'] },
            { path: `/alerts/${atCarrier}`, heading: 'Checks of a pack', windows: ['Close the case'] },
            { path: `/packs/${atSeller}`, heading: 'Pack history' },
            { path: '/organisations', heading: 'Organisations', windows: ['Suspend distributor', 'Approve pharmacy'] },
        ]],
    ];
    const examined = await openCase(regulator, atCarrier);
    try {
        const faults = await Promise.all(visits.map(async ([page, role, own]) => {
            const found: string[] = [];
            for (const visit of [...shared, ...own]) {
                found.push(...await look(page, role, visit));
            }
            return [...found, ...await lookAtMenu(page, role)];
        }));
        expect(faults.flat()).toEqual([]);
    } finally {
        await closeCase(regulator, examined);
    }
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

test('the address of a QR code sends the label to the check only, and loses it', async ({ office }) => {
    const page = await office.outside();
    const label = `${Buffer.from(FRAGMENT).toString('base64url')}.${'A'.repeat(86)}`;
    const sent: string[] = [];
    page.on('request', request => sent.push(`${request.method()} ${request.url()}`));
    // Nobody signed this label.
    await page.goto(`/verify#${label}`);
    await expect(page.getByRole('heading', { name: 'Not registered' })).toBeVisible();
    await page.waitForLoadState('networkidle');
    expect(new URL(page.url()).hash === '', 'the label has left the address').toBe(true);
    // The page itself, its built files and one question, to our own server and without a query.
    const { origin } = new URL(page.url());
    const asked = sent.map(request => {
        const [method, address] = request.split(' ');
        const url = new URL(address);
        // Never the whole address: it could hold the label.
        return `${method} ${url.origin === origin ? '' : url.origin}${url.pathname}${url.search ? '?' : ''}`;
    });
    expect(asked.filter(request => !/^GET \/assets\/[^?]+$/.test(request))).toEqual(['GET /verify', 'POST /api/v1/verify/scan']);
    expect(await faultsOf(page, '/verify, not registered')).toEqual([]);
});

test('the start of the check passes the same checks', async ({ office }) => {
    const page = await office.outside();
    await page.goto('/verify');
    await expect(page.getByRole('heading', { name: 'Check a medicine pack' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Scan QR code' })).toBeVisible();
    expect(await faultsOf(page, '/verify')).toEqual([]);
});

test('the page for signing in passes the same checks', async ({ office }) => {
    const page = await office.outside();
    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
    expect(await faultsOf(page, 'sign in')).toEqual([]);
});
