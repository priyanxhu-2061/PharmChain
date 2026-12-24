// A recall stops the packs of its batch, whoever holds them.
import { mouse } from './support/hand';
import { handOver, makeBatch } from './support/prepare';
import { answerTo, openPage, showPackToSell } from './support/steps';
import { faultsOf } from './support/checkPage';
import { expect, test } from './support/test';

test('the regulator recalls a batch, and the pharmacy can no longer sell its packs', async ({ office }) => {
    const [maker, carrier, seller, regulator] = await Promise.all([
        office.enter('MANUFACTURER'), office.enter('DISTRIBUTOR'), office.enter('PHARMACY'), office.enter('REGULATOR'),
    ]);
    const { name, batchId, packs } = await makeBatch(maker, 2);
    await handOver(maker, carrier, 'DistributorMSP', packs);
    await handOver(carrier, seller, 'PharmacyMSP', packs);
    // Before the recall, so that the page does not know of it.
    await showPackToSell(seller, mouse, packs[0]);

    await openPage(regulator, mouse, 'Recalls');
    await regulator.getByRole('button', { name: 'Ask for a recall' }).click();
    const form = regulator.getByRole('dialog', { name: 'Ask for a recall' });
    await form.getByLabel('Batch number, or a part of it').fill(name.slice(0, -1));
    await form.getByRole('button', { name: 'Search' }).click();
    await form.getByRole('button', { name: `Choose batch ${name}` }).click();
    await form.getByLabel('Reason').fill('A test of the pages');
    await answerTo(regulator, /\/recalls$/, () => form.getByRole('button', { name: 'Ask for the recall' }).click());
    await expect(regulator.getByText('The recall is requested.')).toBeVisible();

    await regulator.getByRole('link', { name, exact: true }).click();
    await regulator.getByRole('button', { name: 'Approve recall' }).click();
    const question = regulator.getByRole('dialog', { name: 'Approve this recall?' });
    await question.getByLabel('Batch number').fill(name);
    await question.getByRole('button', { name: 'Approve recall' }).click();
    await expect(regulator.getByText('The recall is approved.')).toBeVisible();

    office.willRefuse('/api/v1/sales', 409);
    await answerTo(seller, /\/sales$/, () => seller.getByRole('button', { name: 'Sell this pack' }).click(), 409);
    await expect(seller.getByRole('alert')).toContainText('This batch is recalled.');
    await expect(seller.getByRole('button', { name: 'Sell this pack' })).toBeHidden();

    await seller.goto(`/stock?batch_id=${batchId}`);
    const rows = seller.getByRole('table', { name: 'Stock' }).getByRole('row');
    await expect(rows).toHaveCount(1 + packs.length);
    for (const pack of packs) {
        const row = rows.filter({ hasText: pack });
        await expect(row.getByRole('cell', { name: 'Recalled At pharmacy' })).toBeVisible();
        await expect(row.getByRole('link', { name: `Sell pack ${pack}` })).toHaveCount(0);
    }

    await openPage(seller, mouse, 'Recalls');
    await seller.getByRole('link', { name, exact: true }).click();
    await expect(seller.getByText('Do not ship, accept or sell packs of this batch.')).toBeVisible();
    expect(await faultsOf(seller, 'an approved recall')).toEqual([]);
});
