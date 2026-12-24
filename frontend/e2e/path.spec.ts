// One set of packs from the manufacturer to its sale, on screen and on the real ledger.
import type { Browser, Page } from '@playwright/test';
import { quietly, type Role } from './support/accounts';
import { faultsOf } from './support/checkPage';
import { type Hand, keyboard, mouse } from './support/hand';
import { readSheet } from './support/print';
import { accept, addMedicine, answerTo, expectWholeHistory, type Label, leaveLabels, makePacks, newName, registerBatch, shipBatch, showPackToSell, showStockFromBatch, showStockFromMenu } from './support/steps';
import { expect, test } from './support/test';

const PACKS = 3;

// Prints the sheet to a PDF, reads it back, and leaves it. Gives numbers only, no code: what a test
// compares is printed when it differs.
async function printLabels(page: Page, browser: Browser, hand: Hand, labels: Label[]) {
    // The browser of the test has no print window.
    await page.evaluate(() => {
        window.print = () => void (document.body.dataset.printed = 'yes');
    });
    await hand.press(page.getByRole('button', { name: 'Print sheet' }));
    const printWindow = await page.evaluate(() => document.body.dataset.printed);

    const { pages, qrTexts } = await readSheet(browser, await page.pdf({ preferCSSPageSize: true }));
    const codesOnPage = () => page.evaluate(codes => codes.filter(code => document.body.textContent.includes(code)).length,
        labels.map(({ scratchCode }) => scratchCode));
    const codesShown = await codesOnPage();
    await leaveLabels(page, hand);
    return {
        printWindow, pages, codesShown, codesAfterwards: await codesOnPage(),
        qrCodesRead: qrTexts.filter(text => text !== null).length,
        sameAsApi: labels.filter(({ qrText }, at) => qrTexts[at] === qrText).length,
    };
}

async function walk(browser: Browser, enter: (role: Role, hand: Hand) => Promise<Page>, hand: Hand) {
    const name = newName();
    const maker = await enter('MANUFACTURER', hand);
    await addMedicine(maker, hand, name);
    await registerBatch(maker, hand, name);
    const labels = await makePacks(maker, hand, PACKS);
    expect(await quietly('look at the label sheet', () => faultsOf(maker, 'the label sheet'))).toEqual([]);
    expect(await quietly('look at the question before the labels go', async () => {
        await hand.press(maker.getByRole('button', { name: 'I have printed them' }));
        await expect(maker.getByRole('dialog', { name: 'Are all labels printed?' })).toBeVisible();
        const faults = await faultsOf(maker, 'the question before the labels go');
        await hand.press(maker.getByRole('button', { name: 'Not yet' }));
        return faults;
    })).toEqual([]);
    expect(await quietly('print the label sheet and leave it', () => printLabels(maker, browser, hand, labels)))
        .toEqual({ printWindow: 'yes', pages: 1, codesShown: PACKS, codesAfterwards: 0, qrCodesRead: PACKS, sameAsApi: PACKS });

    const carrier = await enter('DISTRIBUTOR', hand);
    await showStockFromBatch(maker, hand);
    await accept(carrier, hand, await shipBatch(maker, hand, name, 'distributor', PACKS), PACKS);
    const seller = await enter('PHARMACY', hand);
    await showStockFromMenu(carrier, hand, name);
    await accept(seller, hand, await shipBatch(carrier, hand, name, 'pharmacy', PACKS), PACKS);

    const code = labels[0].unitCode;
    await showPackToSell(seller, hand, code);
    return { seller, code };
}

test('three packs are made, labelled, shipped twice, and one is sold, once', async ({ browser, office }) => {
    const { seller, code } = await walk(browser, office.enter, mouse);
    // The same pack on a second till, opened before the first one sells it.
    const secondTill = await seller.context().newPage();
    await secondTill.goto('/sales');
    await showPackToSell(secondTill, mouse, code);

    const sell = (page: Page, status: number) =>
        answerTo(page, /\/sales$/, () => mouse.press(page.getByRole('button', { name: 'Sell this pack' })), status);
    await sell(seller, 201);
    await expect(seller.getByText('The pack is sold.')).toBeVisible();
    office.willRefuse('/api/v1/sales', 409);
    await sell(secondTill, 409);
    await expect(secondTill.getByRole('alert')).toContainText('This pack has already been sold.');
    await expect(secondTill.getByRole('button', { name: 'Sell this pack' })).toBeHidden();

    await expectWholeHistory(seller, mouse, code);
});

test('the same path with the keyboard alone', async ({ browser, office }) => {
    const { seller, code } = await walk(browser, office.enter, keyboard);
    await answerTo(seller, /\/sales$/, () => keyboard.press(seller.getByRole('button', { name: 'Sell this pack' })));
    await expect(seller.getByText('The pack is sold.')).toBeVisible();
    await expectWholeHistory(seller, keyboard, code);
});
