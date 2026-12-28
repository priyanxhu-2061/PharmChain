// The buyer's check of a pack, on the real ledger: from the printed label to the one use of its code.
import type { Browser, Page } from '@playwright/test';
import type { components } from '../src/api/schema';
import { quietly } from './support/accounts';
import { codeField, enterCode, labelOf, openLabel, scanLabel, title, watchCode, whatIsKept, wrongCode } from './support/buyer';
import { pictureOf } from './support/camera';
import { faultsOf } from './support/checkPage';
import { keyboard, mouse } from './support/hand';
import { approveRecall, askForRecall, handOver, makeLabels, sell, settle } from './support/prepare';
import { readSheet } from './support/print';
import { addMedicine, expectWholeHistory, leaveLabels, makePacks, moveToPharmacy, newName, registerBatch, sellShownPack, showPackToSell } from './support/steps';
import { expect, test } from './support/test';

const PASSED = 'Registered pack: checks passed';
const LIMIT = 'This check is about the label. It cannot show what is inside the pack.';

const photographSheet = (maker: Page, browser: Browser) => quietly('print the label sheet and take pictures of its QR codes', async () =>
    (await readSheet(browser, await maker.pdf({ preferCSSPageSize: true }))).pictures);

test('a pack goes from the manufacturer to a buyer, and its code passes once', async ({ browser, office }) => {
    const name = newName();
    const maker = await office.enter('MANUFACTURER');
    await addMedicine(maker, mouse, name);
    await registerBatch(maker, mouse, name);
    const [forMouse, forKeyboard] = await makePacks(maker, mouse, 2);
    const [picture, otherPicture] = await photographSheet(maker, browser);
    expect([picture, otherPicture].map(each => each !== null), 'both QR codes are found on the sheet').toEqual([true, true]);
    await quietly('leave the label sheet', () => leaveLabels(maker, mouse));
    const [carrier, seller] = [await office.enter('DISTRIBUTOR'), await office.enter('PHARMACY')];
    await moveToPharmacy([maker, carrier, seller], mouse, name, 2);
    for (const { unitCode } of [forMouse, forKeyboard]) {
        await showPackToSell(seller, mouse, unitCode);
        await sellShownPack(seller, mouse);
    }

    // Two devices whose cameras see the same label.
    const phones = await office.start({ picture: picture! });
    const [first, second] = [await office.outside(phones), await office.outside(phones)];
    const sent = watchCode(first, forMouse.scratchCode);
    await first.goto('/verify');
    await scanLabel(first, mouse);
    await expect(first.getByText(`Example ${name}`)).toBeVisible();
    await enterCode(first, mouse, forMouse.scratchCode, PASSED);
    await expect(first.getByText(LIMIT)).toBeVisible();
    expect(await faultsOf(first, 'the result of a pass')).toEqual([]);
    expect(sent(), 'where the code was sent').toEqual(['body of POST /api/v1/verify/redeem']);
    expect(await whatIsKept(first, forMouse.scratchCode, labelOf(forMouse))).toEqual({ found: [], localStorage: ['medishield-device'], databases: 0, caches: 0 });

    // Opened anew, so only the browser's storage can tell that it is the same device.
    await first.goto('/verify');
    await first.reload();
    await scanLabel(first, mouse);
    await enterCode(first, mouse, forMouse.scratchCode, 'You already checked this pack');
    await expect(first.getByText('It passed on this device.')).toBeVisible();

    await second.goto('/verify');
    await scanLabel(second, mouse);
    await enterCode(second, mouse, forMouse.scratchCode, 'Code already used: possible copy');
    await expect(second.getByText('This is not proof of a copy')).toBeVisible();
    await expect(second.getByText('The code was first used on')).toBeVisible();

    // The other pack with the keyboard alone, and with a slip.
    const third = await office.outside(await office.start({ picture: otherPicture! }));
    await third.goto('/verify');
    await scanLabel(third, keyboard);
    await enterCode(third, keyboard, wrongCode(forKeyboard.scratchCode), 'Scratch code does not match');
    await keyboard.press(third.getByRole('button', { name: 'Enter the code again' }));
    await enterCode(third, keyboard, forKeyboard.scratchCode, PASSED);
    await keyboard.press(third.getByRole('button', { name: 'Check another pack' }));
    await expect(title(third, 'Check a medicine pack')).toBeVisible();

    // Three checks with the right code, and one use on the ledger.
    await expectWholeHistory(seller, mouse, forMouse.unitCode, true);
    await settle(await office.enter('REGULATOR'), forMouse.unitCode);
});

test('a pack of a recalled batch is refused, and its code is not used', async ({ office }) => {
    const [maker, carrier, seller, regulator] = await Promise.all([
        office.enter('MANUFACTURER'), office.enter('DISTRIBUTOR'), office.enter('PHARMACY'), office.enter('REGULATOR'),
    ]);
    const { batchId, labels: [label] } = await makeLabels(maker, 1);
    await handOver(maker, carrier, 'DistributorMSP', [label.unitCode]);
    await handOver(carrier, seller, 'PharmacyMSP', [label.unitCode]);

    const buyer = await office.outside();
    await openLabel(buyer, labelOf(label));
    await enterCode(buyer, mouse, label.scratchCode, 'No sale recorded');
    await sell(seller, label.unitCode);

    const remark = buyer.getByText('A recall of this batch is being examined');
    const recall = await askForRecall(maker, batchId);
    await openLabel(buyer, labelOf(label));
    await expect(title(buyer, 'Enter the scratch code')).toBeVisible();
    await expect(remark).toBeVisible();
    // The page does not know yet that the recall is approved.
    await approveRecall(regulator, recall);
    await enterCode(buyer, mouse, label.scratchCode, 'Recalled: do not use');
    await expect(buyer.getByText('Return it to the pharmacy.')).toBeVisible();
    await expect(remark).toHaveCount(0);

    // From now on the label is enough.
    await openLabel(buyer, labelOf(label));
    await expect(title(buyer, 'Recalled: do not use')).toBeVisible();
    await expect(codeField(buyer)).toHaveCount(0);
    await expectWholeHistory(seller, mouse, label.unitCode);
    // For the code without a sale.
    await settle(regulator, label.unitCode);
});

test('without a connection the page opens again, says that its check is limited, and asks for no code', async ({ office }) => {
    const [maker, carrier, seller, regulator] = await Promise.all([
        office.enter('MANUFACTURER'), office.enter('DISTRIBUTOR'), office.enter('PHARMACY'), office.enter('REGULATOR'),
    ]);
    const [{ labels: [label] }, recalled] = await Promise.all([makeLabels(maker, 1), makeLabels(maker, 1)]);
    await approveRecall(regulator, await askForRecall(maker, recalled.batchId));
    await handOver(maker, carrier, 'DistributorMSP', [label.unitCode]);
    await handOver(carrier, seller, 'PharmacyMSP', [label.unitCode]);
    await sell(seller, label.unitCode);

    // Only so does Chromium register a service worker with a certificate that it does not trust.
    const buyer = await office.outside(await office.start({ args: ['--ignore-certificate-errors'] }));
    // One visit with a connection, and a whole check.
    await openLabel(buyer, labelOf(label));
    await enterCode(buyer, mouse, label.scratchCode, PASSED);
    await expect.poll(() => buyer.evaluate(async () => !!await caches.match('/api/v1/verify/offline-bundle')), { message: 'the list is stored' }).toBe(true);
    // The files and the list, and in neither what must not be kept.
    expect(await whatIsKept(buyer, label.scratchCode, labelOf(label))).toEqual({ found: [], localStorage: ['medishield-device'], databases: 0, caches: 2 });

    office.willLoseConnection();
    await buyer.context().setOffline(true);
    const [worker] = buyer.context().serviceWorkers();
    const reached = await worker.evaluate(() => fetch('/verify', { cache: 'no-store' }).then(() => true, () => false));
    expect(reached, 'the service worker reaches the server').toBe(false);

    await buyer.close();
    const again = await buyer.context().newPage();
    const answer = await openLabel(again, labelOf(label));
    expect(answer!.fromServiceWorker(), 'the page came from the service worker').toBe(true);
    await expect(title(again, 'Limited check, not current')).toBeVisible();
    await expect(again.getByText('This is neither a pass nor a failure.')).toBeVisible();
    await expect(again.getByText('Scratch code not checked')).toBeVisible();
    await expect(again.getByRole('textbox')).toHaveCount(0);
    expect(await faultsOf(again, 'the limited check')).toEqual([]);

    await openLabel(again, labelOf(recalled.labels[0]));
    await expect(title(again, 'Recalled: do not use')).toBeVisible();
    await expect(again.getByRole('heading', { level: 2, name: 'Limited check, not current' })).toBeVisible();
    expect(await faultsOf(again, 'the limited check of a recalled pack')).toEqual([]);

    await openLabel(again, NO_LABEL_OF_OURS);
    await expect(title(again, 'Label not confirmed')).toBeVisible();
    expect(await faultsOf(again, 'the limited check of a label that nobody signed')).toEqual([]);

    // With a connection the same button leads to the full check.
    await openLabel(again, labelOf(label));
    await expect(title(again, 'Limited check, not current')).toBeVisible();
    await again.context().setOffline(false);
    await again.getByRole('button', { name: 'Try again' }).click();
    await expect(title(again, 'Enter the scratch code')).toBeVisible();

    // On a phone whose clock is past the expiry date.
    await again.context().setOffline(true);
    await again.clock.setFixedTime('2150-01-01T12:00:00Z');
    await openLabel(again, labelOf(label));
    await expect(title(again, 'Expired: do not use')).toBeVisible();
    await expect(again.getByRole('heading', { level: 2, name: 'Limited check, not current' })).toBeVisible();
    expect(await faultsOf(again, 'the limited check of an expired pack')).toEqual([]);
});

type Check = components['schemas']['CheckOut'];
const INVENTED: Check = {
    result: 'READY',
    pack: {
        brandName: 'Example', genericName: 'paracetamol', strength: '500 mg', dosageForm: 'tablet', batchNo: 'INVENTED-1',
        manufactureDate: '2026-01-01', expiryDate: '2099-12-12', manufacturer: 'Example manufacturer',
    },
    expired: false, recallRequested: false, reference: 'K7QM2XPA', checkedAt: '2026-12-27T12:00:00Z', firstUsedAt: null, unusualActivity: false,
};
const RESULTS: [Check['result'], string][] = [
    ['NOT_REGISTERED', 'Not registered'], ['RECORD_MISMATCH', 'Record does not match'], ['RECALLED', 'Recalled: do not use'],
    ['TRY_LATER', 'Too many wrong codes'], ['WRONG_CODE', 'Scratch code does not match'], ['NO_SALE', 'No sale recorded'],
    ['ALREADY_CHECKED', 'You already checked this pack'], ['ALREADY_USED', 'Code already used: possible copy'],
    ['WAITING', 'Not confirmed yet'], ['PASSED', PASSED],
];
// Of the right form, and invented.
const NO_LABEL_OF_OURS = `e30.${'A'.repeat(86)}`;
const NO_CODE_OF_OURS = 'ABCDE-23456';

// The answers are invented here, because some of these states cannot be brought about at will.
test('every screen of the check passes axe and has no sideways scroll', async ({ office }) => {
    const page = await office.outside();
    // null: no answer at all.
    let answer: Partial<Check> | number | null = {};
    let letGo = () => {};
    let held = Promise.resolve();
    const hold = () => void (held = new Promise(done => letGo = done));
    await page.route(/\/api\/v1\/verify\/(scan|redeem)$/, async route => {
        await held;
        if (answer === null) {
            return route.abort('internetdisconnected');
        }
        if (typeof answer === 'number') {
            return route.fulfill({ status: answer, json: { code: 'INTERNAL', message: 'invented' } });
        }
        return route.fulfill({ json: { ...INVENTED, ...answer } });
    });
    const faults: string[] = [];
    async function look(heading: string) {
        await expect(title(page, heading)).toBeVisible();
        faults.push(...await faultsOf(page, heading));
    }
    async function open(first: typeof answer) {
        answer = first;
        await openLabel(page, NO_LABEL_OF_OURS);
    }
    const send = () => page.getByRole('button', { name: 'Check this pack' }).click();

    hold();
    await open({ expired: true, recallRequested: true });
    await look('Checking the label');
    letGo();
    await look('Enter the scratch code');
    await send();
    await expect(page.getByText('Enter the code from the label.')).toBeVisible();
    await look('Enter the scratch code');
    await codeField(page).fill(NO_CODE_OF_OURS);
    hold();
    await send();
    await expect(page.getByRole('button', { name: 'Checking' })).toBeVisible();
    await look('Enter the scratch code');
    // An expired pack does not look like a pass.
    answer = { result: 'PASSED', expired: true, recallRequested: true };
    letGo();
    await look('Expired');
    await expect(page.getByRole('heading', { level: 2, name: PASSED })).toBeVisible();

    // Nor does one with unusual activity.
    await open({});
    await codeField(page).fill(NO_CODE_OF_OURS);
    answer = { result: 'PASSED', unusualActivity: true };
    await send();
    await look('Unusual activity was seen for this pack');
    await expect(page.getByRole('heading', { level: 2, name: PASSED })).toBeVisible();

    for (const [result, heading] of RESULTS) {
        await open({});
        await codeField(page).fill(NO_CODE_OF_OURS);
        answer = {
            result, firstUsedAt: result.startsWith('ALREADY') ? '2026-12-26T12:00:00Z' : null,
            ...(['NOT_REGISTERED', 'RECORD_MISMATCH'].includes(result) && { pack: null }),
        };
        await send();
        await look(heading);
        await expect(page.getByText(LIMIT)).toBeVisible();
    }

    // A browser that stores nothing.
    await page.addInitScript(() => {
        Storage.prototype.setItem = () => {
            throw new DOMException('refused', 'QuotaExceededError');
        };
    });
    await open({});
    await expect(page.getByText('This browser cannot remember this check')).toBeVisible();
    await look('Enter the scratch code');

    office.willLoseConnection();
    await open({});
    await codeField(page).fill(NO_CODE_OF_OURS);
    answer = null;
    await send();
    await expect(page.getByText('We did not get an answer.')).toBeVisible();
    await look('Not confirmed yet');
    office.willRefuse('/api/v1/verify/scan', 500);
    await open(500);
    await look('The check did not work');
    await openLabel(page, 'nothing');
    await expect(page.getByText('This address has no complete label')).toBeVisible();
    await look('Check a medicine pack');
    expect(faults).toEqual([]);
});

test('the scanner passes the same checks, and opens no address that it reads', async ({ office }) => {
    const page = await office.outside(await office.start({ picture: pictureOf('https://example.com/verify') }));
    const asked: string[] = [];
    page.on('request', request => asked.push(new URL(request.url()).host));
    await page.goto('/verify');
    await page.getByRole('button', { name: 'Scan QR code' }).click();
    await expect(page.getByText('This is not a MediShield label')).toBeVisible();
    expect(await faultsOf(page, 'the scanner')).toEqual([]);
    await expect(title(page, 'Scan the QR code')).toBeVisible();
    expect([...new Set(asked)]).toEqual([new URL(page.url()).host]);

    const without = await office.outside(await office.start({ args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream=device-count=0'] }));
    await without.goto('/verify');
    await without.getByRole('button', { name: 'Scan QR code' }).click();
    await expect(without.getByText('No camera found')).toBeVisible();
    expect(await faultsOf(without, 'the scanner without a camera')).toEqual([]);
});
