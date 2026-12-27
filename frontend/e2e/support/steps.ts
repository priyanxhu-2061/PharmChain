// What the people of the four organisations do on screen, one function for each task.
import { expect, type Page, type Response } from '@playwright/test';
import { quietly } from './accounts';
import type { Hand } from './hand';

export interface Label {
    unitCode: string;
    qrText: string;
    scratchCode: string;
}

// The ledger and the database are kept, and a code can be used only once.
export const newName = () => `UI-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`.toUpperCase();

// Does something that sends a write, and gives the answer of the API to it.
export async function answerTo<T>(page: Page, path: RegExp, act: () => Promise<void>, expected = 201): Promise<T> {
    const [answer] = await Promise.all([
        page.waitForResponse((response: Response) => response.request().method() === 'POST' && path.test(new URL(response.url()).pathname)),
        act(),
    ]);
    // 202: the ledger did not answer in time. The path cannot go on from there.
    expect(answer.status(), `status of the answer to ${path}`).toBe(expected);
    return answer.json();
}

export async function openPage(page: Page, hand: Hand, name: string) {
    await hand.press(page.getByRole('navigation', { name: 'Pages' }).getByRole('link', { name, exact: true }));
    // Two pages have the same field for a pack code. What is typed too early goes to the old one.
    await expect(page.getByRole('heading', { level: 1, name, exact: true })).toBeVisible();
}

export async function addMedicine(page: Page, hand: Hand, name: string) {
    await openPage(page, hand, 'Medicines');
    await hand.press(page.getByRole('button', { name: 'Add medicine' }));
    const form = page.getByRole('dialog', { name: 'Add medicine' });
    await hand.write(form.getByLabel('Code'), name);
    await hand.write(form.getByLabel('Brand name'), `Example ${name}`);
    await hand.write(form.getByLabel('Generic name'), 'paracetamol');
    await hand.write(form.getByLabel('Strength'), '500 mg');
    await hand.write(form.getByLabel('Dosage form'), 'tablet');
    await hand.press(form.getByRole('button', { name: 'Add', exact: true }));
    await expect(page.getByText('The medicine is added.')).toBeVisible();
}

// Ends on the page of the new batch.
export async function registerBatch(page: Page, hand: Hand, name: string) {
    await openPage(page, hand, 'Batches');
    await hand.press(page.getByRole('button', { name: 'Register batch' }));
    const form = page.getByRole('dialog', { name: 'Register batch' });
    await hand.choose(form.getByLabel('Medicine'), `Example ${name}, 500 mg (${name})`);
    await hand.write(form.getByLabel('Batch number'), name);
    await hand.date(form.getByLabel('Manufacture date'), '2026-01-01');
    await hand.date(form.getByLabel('Expiry date'), '2099-12-12');
    await answerTo(page, /\/batches$/, () => hand.press(form.getByRole('button', { name: 'Register' })));
    await expect(page.getByText('The batch is registered.')).toBeVisible();
    // The list is in the order of the numbers, so a new batch need not be on its first page.
    await hand.write(page.getByLabel('Batch number, or a part of it'), name);
    await hand.press(page.getByRole('button', { name: 'Search' }));
    await hand.press(page.getByRole('link', { name, exact: true }));
    await expect(page.getByRole('heading', { name: `Batch ${name}` })).toBeVisible();
}

// Ends on the label sheet. From here on no error may quote the page: see quietly().
export async function makePacks(page: Page, hand: Hand, count: number): Promise<Label[]> {
    await hand.press(page.getByRole('button', { name: 'Make packs' }));
    const form = page.getByRole('dialog', { name: 'Make packs' });
    await hand.write(form.getByLabel('Number of packs'), String(count));
    const { labels } = await answerTo<{ labels: Label[] }>(page, /\/units$/, () => hand.press(form.getByRole('button', { name: 'Make packs' })));
    await quietly('see the label sheet', () => expect(page.getByRole('heading', { name: `Labels for ${count} new packs` })).toBeVisible());
    return labels;
}

export async function leaveLabels(page: Page, hand: Hand) {
    await hand.press(page.getByRole('button', { name: 'I have printed them' }));
    await hand.press(page.getByRole('button', { name: 'Yes, all are printed' }));
    await expect(page.getByRole('button', { name: 'Make packs' })).toBeVisible();
}

// From the page of the batch, where leaveLabels() ends, to its packs.
const showStockFromBatch = (page: Page, hand: Hand) =>
    hand.press(page.getByRole('link', { name: 'Show the packs of this batch in the stock' }));

const PAGE_SIZE = 50;

// From the menu to the packs of one batch, by its number in the list. The list is in the order of the
// pack codes, which are random, so the batch may be on a later page. The server's answer says whether it
// is on this one: what is on screen may still be the list from before.
async function showStockFromMenu(page: Page, hand: Hand, name: string) {
    let turn = () => openPage(page, hand, 'Stock');
    for (;;) {
        const [answer] = await Promise.all([
            page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/units'),
            turn(),
        ]);
        // One more than the page shows, if there is a next page.
        const packs: { batchNo: string }[] = await answer.json();
        if (packs.slice(0, PAGE_SIZE).some(({ batchNo }) => batchNo === name)) {
            return hand.press(page.getByRole('link', { name: `${name}, show only this batch` }).first());
        }
        expect(packs.length, `there is a next page to look for ${name}`).toBeGreaterThan(PAGE_SIZE);
        turn = () => hand.press(page.getByRole('button', { name: 'Next' }));
    }
}

// Ships every pack of the one batch that the stock shows, and gives the ID of the shipment.
async function shipBatch(page: Page, hand: Hand, name: string, receiver: string, packs: number): Promise<string> {
    await expect(page.getByText(`Only batch ${name}`)).toBeVisible();
    await hand.tick(page.getByRole('checkbox', { name: 'Select all on this page' }));
    await expect(page.getByText(`${packs} of 100 selected`)).toBeVisible();
    await hand.press(page.getByRole('button', { name: 'Ship selected' }));
    const form = page.getByRole('dialog', { name: `Ship ${packs} packs` });
    await hand.choose(form.getByLabel('Receiver'), receiver);
    const { id } = await answerTo<{ id: string }>(page, /\/shipments$/, () => hand.press(form.getByRole('button', { name: 'Ship', exact: true })));
    await expect(page.getByText('The shipment is made.')).toBeVisible();
    return id;
}

async function accept(page: Page, hand: Hand, shipmentId: string, packs: number) {
    await openPage(page, hand, 'Shipments');
    await hand.press(page.getByRole('link', { name: shipmentId.slice(0, 8) }));
    await hand.press(page.getByRole('button', { name: 'Accept', exact: true }));
    const question = page.getByRole('dialog', { name: `Accept ${packs} packs?` });
    await hand.press(question.getByRole('button', { name: `Accept ${packs} packs` }));
    await expect(page.getByText('The packs are accepted.')).toBeVisible();
}

// Ships all packs of the batch whose page the manufacturer has open, over the distributor to the pharmacy.
export async function moveToPharmacy([maker, carrier, seller]: Page[], hand: Hand, name: string, packs: number) {
    await showStockFromBatch(maker, hand);
    await accept(carrier, hand, await shipBatch(maker, hand, name, 'distributor', packs), packs);
    await showStockFromMenu(carrier, hand, name);
    await accept(seller, hand, await shipBatch(carrier, hand, name, 'pharmacy', packs), packs);
}

// Up to the question. "Sell this pack" is still to be pressed.
export async function showPackToSell(page: Page, hand: Hand, code: string) {
    await openPage(page, hand, 'Sales');
    await hand.write(page.getByLabel('Pack code, or the text of its QR code'), code);
    await hand.press(page.getByRole('button', { name: 'Show pack' }));
    await expect(page.getByRole('button', { name: 'Sell this pack' })).toBeVisible();
}

// The answer to that question.
export async function sellShownPack(page: Page, hand: Hand) {
    await answerTo(page, /\/sales$/, () => hand.press(page.getByRole('button', { name: 'Sell this pack' })));
    await expect(page.getByText('The pack is sold.')).toBeVisible();
}

// The history of a pack from its registration to its sale, or to the use of its scratch code.
export async function expectWholeHistory(page: Page, hand: Hand, code: string, codeUsed = false) {
    await openPage(page, hand, 'Pack history');
    await hand.write(page.getByLabel('Pack code, or the text of its QR code'), code);
    await hand.press(page.getByRole('button', { name: 'Show history' }));
    await expect(page.getByText('Our record of this pack matches the ledger')).toBeVisible();
    const steps = page.getByRole('list', { name: 'Steps, oldest first' }).getByRole('listitem');
    await expect(steps).toContainText([
        'RegisteredHeld by manufacturer', 'In transitHeld by manufacturer',
        'At distributorHeld by distributor', 'In transitHeld by distributor',
        'At pharmacyHeld by pharmacy', 'SoldHeld by pharmacy', ...(codeUsed ? ['RedeemedHeld by pharmacy'] : []),
    ]);
    await expect(steps).toHaveCount(codeUsed ? 7 : 6);
}
