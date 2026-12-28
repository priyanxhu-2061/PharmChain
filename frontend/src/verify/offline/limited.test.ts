import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { fakeApi, noConnection } from '../../test/fakeApi';
import { limitedCheck } from './limited';
import { ascii, bundle, decomposed, devanagari, recalling } from './testing';

const BUNDLE = 'GET /verify/offline-bundle';

// What the service worker answers with, and whether there is one.
function stored(json: unknown, controller: object | null = {}) {
    vi.stubGlobal('navigator', { ...navigator, serviceWorker: { controller } });
    return fakeApi({ [BUNDLE]: { status: 200, json } });
}

// What is told of the list itself, on 15 January 2027.
const LIST = { listedAt: bundle.generatedAt, listIsOld: false, clockBehind: false, dayFrom: 'PHONE' };

beforeEach(() => vi.useFakeTimers({ now: new Date('2027-01-15T12:00:00Z'), toFake: ['Date'] }));
afterEach(() => vi.useRealTimers());

test.each([ascii, devanagari, decomposed])('a label with the right signature: $fields.batchNo', async ({ label, fields }) => {
    stored(bundle);
    expect(await limitedCheck(label)).toEqual({
        ...LIST,
        label: { batchNo: fields.batchNo.normalize('NFC'), expiryDate: fields.expiryDate, maker: 'Himal Medicines', expired: false, recalled: false },
    });
});

test('nothing of a label with a wrong signature is told, also if its batch is recalled', async () => {
    stored(recalling(ascii.fields));
    expect(await limitedCheck(ascii.forged)).toEqual({ ...LIST, label: null });
});

test('nothing of a label of a manufacturer that is not on the list is told', async () => {
    stored({ ...bundle, manufacturers: bundle.manufacturers.slice(0, 1) });
    expect(await limitedCheck(ascii.label)).toEqual({ ...LIST, label: null });
});

test('a text that only looks like a label is not confirmed', async () => {
    stored(bundle);
    expect(await limitedCheck(`AAAA.${'A'.repeat(86)}`)).toEqual({ ...LIST, label: null });
});

// The label's date is 30 November 2028, which is still valid itself. The later day counts, in UTC.
test.each([
    ['2028-11-30T23:59:59Z', '2026-12-20T08:20:00Z', false, 'PHONE'],
    ['2028-12-01T00:00:00Z', '2026-12-20T08:20:00Z', true, 'PHONE'],
    ['2027-01-01T00:00:00Z', '2028-12-20T08:20:00Z', true, 'LIST'],
    ['2027-01-01T00:00:00Z', '2028-11-30T23:59:59Z', false, 'LIST'],
    ['2027-01-01T00:00:00Z', '2028-12-01T00:00:00Z', true, 'LIST'],
    ['2028-12-02T00:00:00Z', '2028-12-01T00:00:00Z', true, 'PHONE'],
    // A few minutes apart on the same day.
    ['2028-11-30T10:00:00Z', '2028-11-30T10:05:00Z', false, 'PHONE'],
])('phone at %s, list of %s: expired %s, by %s', async (now, generatedAt, expired, dayFrom) => {
    vi.setSystemTime(new Date(now));
    stored({ ...bundle, generatedAt });
    expect(await limitedCheck(ascii.label)).toMatchObject({ dayFrom, label: { expired } });
});

test.each([
    ['2026-12-20T08:20:00Z', false], ['2026-12-19T08:20:00Z', false], ['2026-12-19T08:19:59Z', true], ['2020-01-01T00:00:00Z', true],
])('with the list of 20 December 2026, 08:20, a phone at %s seems wrong: %s', async (now, clockBehind) => {
    vi.setSystemTime(new Date(now));
    stored({ ...bundle, generatedAt: '2026-12-20T08:20:00Z' });
    expect(await limitedCheck(ascii.label)).toMatchObject({ clockBehind, listIsOld: false });
});

test.each([['2027-01-19T08:20:00Z', false], ['2027-01-19T08:20:01Z', true]])('at %s the list of 20 December 2026, 08:20, is older than 30 days: %s', async (now, listIsOld) => {
    vi.setSystemTime(new Date(now));
    stored({ ...bundle, generatedAt: '2026-12-20T08:20:00Z' });
    expect(await limitedCheck(ascii.forged)).toMatchObject({ listIsOld, label: null });
});

test.each([ascii, devanagari, decomposed])('a recalled batch is found: $fields.batchNo', async ({ label, fields }) => {
    // Our records may hold the letters in the other form.
    for (const form of ['NFC', 'NFD']) {
        stored(recalling({ ...fields, batchNo: fields.batchNo.normalize(form) }));
        expect((await limitedCheck(label))?.label?.recalled).toBe(true);
    }
});

test.each([{ mspId: 'OtherMSP' }, { medicineCode: 'PCM650' }, { batchNo: 'PCM-2026-002' }])('a recalled batch with another %j is another batch', async change => {
    stored(recalling({ ...ascii.fields, ...change }));
    expect((await limitedCheck(ascii.label))?.label?.recalled).toBe(false);
});

test('without a list, with a damaged one or without a service worker there is no limited check', async () => {
    stored(bundle).answers[BUNDLE] = noConnection;
    expect(await limitedCheck(ascii.label)).toBeNull();
    stored({ ...bundle, recalledBatches: undefined });
    expect(await limitedCheck(ascii.label)).toBeNull();
    stored({ ...bundle, manufacturers: [{ ...bundle.manufacturers[1], labelPublicKey: 'damaged' }] });
    expect(await limitedCheck(ascii.label)).toBeNull();
    const server = stored(bundle, null);
    expect(await limitedCheck(ascii.label)).toBeNull();
    expect(server.calls).toEqual([]);
});

test('without Web Crypto there is no limited check', async () => {
    stored(bundle);
    vi.stubGlobal('crypto', {});
    expect(await limitedCheck(ascii.label)).toBeNull();
});

test('the list is asked for without a cookie, and nothing of the label goes along', async () => {
    const server = stored(bundle);
    const sent = vi.spyOn(globalThis, 'fetch');
    await limitedCheck(ascii.label);
    expect(server.calls.map(({ method, path, body }) => [method, path, body])).toEqual([['GET', '/verify/offline-bundle', undefined]]);
    expect(sent.mock.calls[0][1]?.credentials).toBe('omit');
});
