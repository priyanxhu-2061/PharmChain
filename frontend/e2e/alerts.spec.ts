// From the checks of buyers to a closed case, on the running system.
import type { Page } from '@playwright/test';
import { enterCode, labelOf, openLabel, referenceOf, title, wrongCode } from './support/buyer';
import { faultsOf } from './support/checkPage';
import { type Hand, keyboard, mouse } from './support/hand';
import { handOver, makeLabels, openCase, sell, sellNewPack, settle } from './support/prepare';
import { answerTo, type Label, openPage } from './support/steps';
import { expect, test } from './support/test';

const PASSED = 'Registered pack: checks passed';
const USED = 'Code already used: possible copy';
const UNUSUAL = 'Unusual activity was seen for this pack';
const SINCE = 'Counted since the last case was closed.';
const PAGE_SIZE = 50;

// One buyer with a device of their own, who opens the label and enters its code.
async function check(buyer: Page, hand: Hand, label: Label, result: string, code = label.scratchCode) {
    await openLabel(buyer, labelOf(label));
    await enterCode(buyer, hand, code, result);
}

const listed = (regulator: Page, code: string) =>
    regulator.getByRole('table', { name: 'Packs with alerts' }).getByRole('row').filter({ hasText: code });

// Goes from the menu through the whole list, until this pack is on the page. Gives its rules, none if it
// is not listed. The answers of the server tell: what is on screen may still be what was there before.
async function rulesInList(regulator: Page, hand: Hand, code: string): Promise<string[]> {
    let turn = () => openPage(regulator, hand, 'Alerts');
    for (let page = 1, rounds = 1; ; page++) {
        const [answer] = await Promise.all([
            regulator.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/alerts'),
            turn(),
        ]);
        // One more than the page shows, if there is a next page.
        const packs: { unitCode: string; rules: string[] }[] = await answer.json();
        const pack = packs.slice(0, PAGE_SIZE).find(({ unitCode }) => unitCode === code);
        if (pack) {
            await expect(listed(regulator, code)).toHaveCount(1);
            return pack.rules;
        }
        await expect(listed(regulator, code)).toHaveCount(0);
        if (packs.length > PAGE_SIZE) {
            turn = () => hand.press(regulator.getByRole('button', { name: 'Next' }));
        } else if (page > 1 && rounds === 1) {
            // Once more: another test that settles a pack meanwhile moves the next one to a page that
            // was already read.
            rounds = 2;
            page = 0;
            turn = async () => void await regulator.goto('/alerts');
        } else {
            return [];
        }
    }
}

const why = (regulator: Page) => regulator.getByRole('region', { name: 'Why it is listed' });
const usedAgain = (times: string) => `The right scratch code was entered ${times} after its first use, not counting the device known to have used it first.`;

for (const [name, hand] of [['the mouse', mouse], ['the keyboard alone', keyboard]] as const) {
    test(`a second use of a code raises an alert, and a case settles it, with ${name}`, async ({ office }) => {
        const [maker, carrier, seller, regulator] = await Promise.all([
            office.enter('MANUFACTURER'), office.enter('DISTRIBUTOR'), office.enter('PHARMACY'), office.enter('REGULATOR', hand),
        ]);
        const { label, name: batch } = await sellNewPack([maker, carrier, seller]);
        const code = label.unitCode;

        const [first, second, third] = [await office.outside(), await office.outside(), await office.outside()];
        await check(first, hand, label, PASSED);
        // Its score can be above the limit: that depends on the model, and is not the subject here.
        expect((await rulesInList(regulator, hand, code)).filter(rule => rule !== 'SCORE'), 'the rules for a pack that passed').toEqual([]);
        await check(second, hand, label, USED);
        const reference = await referenceOf(second);

        // By the reference, as somebody types it who has heard it on the phone.
        await hand.write(regulator.getByLabel('Reference of a check'), reference.toLowerCase());
        await hand.press(regulator.getByRole('button', { name: 'Find the check' }));
        await expect(title(regulator, 'Checks of a pack')).toBeVisible();
        expect(new URL(regulator.url()).pathname).toBe(`/alerts/${code}`);
        await expect(why(regulator).getByText(usedAgain('once'))).toBeVisible();
        await expect(regulator.getByText(SINCE)).toHaveCount(0);
        const row = regulator.getByRole('table', { name: 'Checks of this pack' }).getByRole('row').filter({ hasText: reference });
        await expect(row.getByRole('cell', { name: 'Device B' })).toBeVisible();
        await expect(row.getByRole('cell', { name: 'Entered the right code' })).toBeVisible();
        await expect(row.getByRole('cell', { name: USED })).toBeVisible();
        expect(await faultsOf(regulator, 'a pack with an alert')).toEqual([]);

        // And in the list.
        expect(await rulesInList(regulator, hand, code), 'the pack is listed').toContain('R1');
        await expect(listed(regulator, code).getByRole('cell', { name: 'High', exact: true })).toBeVisible();
        await expect(listed(regulator, code).getByRole('cell', { name: 'Code used again' })).toBeVisible();
        await expect(listed(regulator, code).getByText(`Batch ${batch}`)).toBeVisible();
        expect(await faultsOf(regulator, 'the list of alerts')).toEqual([]);
        await hand.press(listed(regulator, code).getByRole('link', { name: code }));

        await hand.press(regulator.getByRole('button', { name: 'Open a case' }));
        await hand.press(regulator.getByRole('dialog', { name: 'Open a case?' }).getByRole('button', { name: 'Open the case' }));
        await expect(regulator.getByText('You have opened a case.')).toBeVisible();
        await expect(regulator.getByText('A case is open')).toBeVisible();
        expect(await rulesInList(regulator, hand, code), 'a pack with an open case is listed').toContain('R1');
        await expect(listed(regulator, code).getByText('Case open')).toBeVisible();
        await hand.press(listed(regulator, code).getByRole('link', { name: code }));

        await hand.press(regulator.getByRole('button', { name: 'Close the case' }));
        const form = regulator.getByRole('dialog', { name: 'Close the case?' });
        await hand.press(form.getByRole('button', { name: 'Close the case' }));
        await expect(form.getByText('Choose a decision.')).toBeVisible();
        expect(await faultsOf(regulator, 'the window with a mistake')).toEqual([]);
        await hand.pick(form.getByRole('radiogroup', { name: 'Decision' }), 'Inconclusive');
        await hand.write(form.getByLabel('Reason'), `A test of the pages, ${reference}`);
        await answerTo(regulator, /\/close$/, () => hand.press(form.getByRole('button', { name: 'Close the case' })), 200);
        await expect(regulator.getByText('You have closed the case.')).toBeVisible();
        await expect(regulator.getByText('This pack has no open alerts.')).toBeVisible();
        const settled = regulator.getByRole('region', { name: 'Earlier cases' });
        await expect(settled.getByText('Inconclusive')).toBeVisible();
        await expect(settled.getByText(`A test of the pages, ${reference}`)).toBeVisible();
        await expect(settled.getByText('Code used again')).toBeVisible();
        expect(await faultsOf(regulator, 'a pack with a closed case')).toEqual([]);

        expect(await rulesInList(regulator, hand, code), 'the rules for a settled pack').toEqual([]);
        await openPage(regulator, hand, 'Cases');
        await hand.press(regulator.getByRole('link', { name: 'Closed', exact: true }));
        await expect(regulator.getByRole('table', { name: 'Cases' }).getByRole('row').filter({ hasText: code }).getByText('Inconclusive')).toBeVisible();
        expect(await faultsOf(regulator, 'the closed cases')).toEqual([]);

        // Counted from the end of the case: this is the first use since.
        await check(third, hand, label, USED);
        expect(await rulesInList(regulator, hand, code), 'the pack is listed again').toContain('R1');
        await hand.press(listed(regulator, code).getByRole('link', { name: code }));
        await expect(why(regulator).getByText(usedAgain('once'))).toBeVisible();
        await expect(why(regulator).getByText(SINCE)).toBeVisible();
        await expect(settled.getByText('Inconclusive')).toBeVisible();
        await expect(regulator.getByRole('button', { name: 'Open a case' })).toBeVisible();
        expect(await faultsOf(regulator, 'a pack with alerts after a case')).toEqual([]);
        await settle(regulator, code);
    });
}

test('a buyer is told of the wrong codes of others, and not of an own mistake', async ({ office }) => {
    const [maker, carrier, seller, regulator] = await Promise.all([
        office.enter('MANUFACTURER'), office.enter('DISTRIBUTOR'), office.enter('PHARMACY'), office.enter('REGULATOR'),
    ]);
    const { labels: [guessed, slipped] } = await makeLabels(maker, 2);
    const packs = [guessed.unitCode, slipped.unitCode];
    await handOver(maker, carrier, 'DistributorMSP', packs);
    await handOver(carrier, seller, 'PharmacyMSP', packs);
    await sell(seller, guessed.unitCode);
    const [buyer, stranger] = [await office.outside(), await office.outside()];

    for (let guess = 0; guess < 3; guess++) {
        await check(stranger, mouse, guessed, 'Scratch code does not match', wrongCode(guessed.scratchCode));
    }
    await check(buyer, mouse, guessed, UNUSUAL);
    await expect(buyer.getByRole('heading', { level: 2, name: PASSED })).toBeVisible();
    await expect(buyer.getByText('This does not prove that anything is wrong with it.')).toBeVisible();
    expect(await faultsOf(buyer, 'a pass with unusual activity')).toEqual([]);
    // Said once, with the pass.
    await check(buyer, mouse, guessed, 'You already checked this pack');
    await expect(buyer.getByText(UNUSUAL)).toHaveCount(0);

    // Three slips, and one check before the pharmacy has recorded the sale: all by the same buyer.
    for (let slip = 0; slip < 3; slip++) {
        await check(buyer, mouse, slipped, 'Scratch code does not match', wrongCode(slipped.scratchCode));
    }
    await check(buyer, mouse, slipped, 'No sale recorded');
    await sell(seller, slipped.unitCode);
    await buyer.getByRole('button', { name: 'Check again' }).click();
    await expect(title(buyer, PASSED)).toBeVisible();
    await expect(buyer.getByText(UNUSUAL)).toHaveCount(0);

    // The regulator sees all of it, also on a phone, where each text is in the document twice.
    await regulator.setViewportSize({ width: 375, height: 812 });
    await regulator.goto(`/alerts/${slipped.unitCode}`);
    await expect(why(regulator).getByText('Several wrong codes')).toBeVisible();
    await expect(why(regulator).getByText('The right scratch code was entered once while no sale of this pack was recorded.')).toBeVisible();
    const checks = regulator.getByRole('table', { name: 'Checks of this pack' });
    await expect(checks.getByText('Told: No sale recorded').filter({ visible: true })).toHaveCount(1);
    await expect(checks.getByText('Entered a wrong code').filter({ visible: true })).toHaveCount(3);
    for (const pack of packs) {
        await settle(regulator, pack);
    }
});

test('when the answer to a closing is lost, the page finds the closed case and takes the focus to it', async ({ office }) => {
    const [maker, regulator] = await Promise.all([office.enter('MANUFACTURER'), office.enter('REGULATOR')]);
    const { labels: [{ unitCode }] } = await makeLabels(maker, 1);
    const id = await openCase(regulator, unitCode);
    await regulator.goto(`/alerts/${unitCode}`);

    // The server closes the case, and its answer never arrives.
    let status = 0;
    await regulator.route(`**/api/v1/investigations/${id}/close`, async route => {
        status = (await route.fetch()).status();
        await route.abort('internetdisconnected');
    });
    office.willLoseConnection();
    await keyboard.press(regulator.getByRole('button', { name: 'Close the case' }));
    const form = regulator.getByRole('dialog', { name: 'Close the case?' });
    await keyboard.pick(form.getByRole('radiogroup', { name: 'Decision' }), 'No copy found');
    await keyboard.write(form.getByLabel('Reason'), 'A test of the pages');
    await keyboard.press(form.getByRole('button', { name: 'Close the case' }));

    await expect(regulator.getByText('This case is closed')).toBeVisible();
    expect(status, 'the answer that was lost').toBe(200);
    await expect(regulator.getByRole('dialog')).toHaveCount(0);
    await expect(regulator.getByText('The answer to your request was lost, so the pack was read again.')).toBeVisible();
    await expect(regulator.locator(':focus')).toContainText('This case is closed');
    await expect(regulator.getByRole('region', { name: 'Earlier cases' }).getByText('No copy found')).toBeVisible();
    // Nothing was offered to be closed a second time.
    await expect(regulator.getByRole('button', { name: 'Open a case' })).toBeVisible();
    await expect(regulator.getByRole('button', { name: 'Close the case' })).toHaveCount(0);
});
