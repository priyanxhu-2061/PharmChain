import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { StrictMode } from 'react';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { fakeApi, later, noConnection, refusal } from '../../test/fakeApi';
import { told } from '../testing';
import { VerifyApp } from '../VerifyApp';
import { ascii, bundle, recalling } from './testing';

const SCAN = 'POST /verify/scan';
const REDEEM = 'POST /verify/redeem';
const BUNDLE = 'GET /verify/offline-bundle';
const LIMITED = 'Limited check, not current';
type Answers = Parameters<typeof fakeApi>[0];

beforeEach(() => {
    localStorage.clear();
    vi.useFakeTimers({ now: new Date('2027-01-15T12:00:00Z'), toFake: ['Date'] });
    Object.defineProperty(navigator, 'serviceWorker', { configurable: true, value: { controller: {} } });
});
afterEach(() => {
    vi.useRealTimers();
    Reflect.deleteProperty(navigator, 'serviceWorker');
});

function open(list: object = bundle, answers: Answers = {}, label = ascii.label) {
    window.history.replaceState(null, '', `/verify#${label}`);
    const server = fakeApi({ [SCAN]: noConnection, [BUNDLE]: { status: 200, json: list }, ...answers });
    render(<StrictMode><VerifyApp/></StrictMode>);
    return { server, user: userEvent.setup() };
}
const heading = (name: string) => screen.findByRole('heading', { level: 1, name });
const press = (name: string) => screen.getByRole('button', { name });
const words = () => document.querySelector('main')!.textContent!;

test('a label that got no answer is compared with the stored list, and the page says how little that is', async () => {
    open();
    const title = await heading(LIMITED);
    expect(document.activeElement).toBe(title);
    expect(words()).toMatch(/list is from 20 Dec 2026/);
    const facts = within(screen.getByRole('list')).getAllByRole('listitem');
    expect(facts.map(fact => fact.querySelector('p')!.textContent)).toEqual([
        'Not on the stored recall list', 'Expiry date not passed', 'Signed by a known manufacturer', 'Scratch code not checked',
    ]);
    facts.forEach(fact => expect(fact.querySelector('svg')).not.toBeNull());
    for (const said of [/PCM-2026-001/, /30 Nov 2028/, /Himal Medicines/, /cannot notice a copy/, /clock of this phone/, /later recall is not on it/, /cannot show what is inside the pack/]) {
        expect(words()).toMatch(said);
    }
});

test.each([['as it is', bundle], ['recalled', recalling(ascii.fields)], ['of nobody', { ...bundle, manufacturers: [] }]])(
    'no colour or word of a pass, and no field for the code: %s', async (_, list) => {
        open(list);
        await screen.findByRole('button', { name: 'Try again' });
        expect(document.body.innerHTML).not.toMatch(/-good|circle-check|lucide-check|badge-check|shield-check/);
        expect(words()).not.toMatch(/genuine|authentic|\bsafe\b|\breal\b|passes|checks passed/i);
        expect(document.querySelectorAll('input, textarea, form')).toHaveLength(0);
    });

test('a recalled batch is read first, before that the check is limited', async () => {
    vi.setSystemTime(new Date('2029-01-01T00:00:00Z'));
    open(recalling(ascii.fields));
    const title = await heading('Recalled: do not use');
    expect(document.activeElement).toBe(title);
    expect(document.title).toMatch(/^Recalled: do not use/);
    expect(words().replace(/^MediShield/, '')).toMatch(/^Recalled: do not use/);
    expect(screen.getByRole('heading', { level: 2, name: LIMITED })).toBeDefined();
    // Expired as well, which is then the first of the other lines.
    expect(screen.getAllByRole('listitem')[0].textContent).toMatch(/^Expired: do not use/);
    expect(screen.getAllByText('Recalled: do not use')).toHaveLength(1);
});

test('an expired label says not to use it, and by which clock', async () => {
    vi.setSystemTime(new Date('2028-12-01T00:00:00Z'));
    open();
    await heading('Expired: do not use');
    expect(words()).toMatch(/30 Nov 2028\. By the clock of this phone, that date has passed/);
    expect(screen.getByRole('heading', { level: 2, name: LIMITED })).toBeDefined();
});

test.each([['a wrong signature', bundle, ascii.forged], ['a manufacturer that is not on the list', { ...bundle, manufacturers: [] }, ascii.label]])(
    '%s: not confirmed, ask the pharmacy, and nothing that the label says', async (_, list, label) => {
        open(list, {}, label);
        await heading(LIMITED);
        expect(words()).toMatch(/This label could not be confirmed.*newer than the list.*Ask the pharmacy/);
        expect(words()).not.toMatch(/PCM-2026-001|2028|Himal|Signed by/);
    });

test('"Try again" asks the server, and its answer takes over', async () => {
    const { server, user } = open();
    await heading(LIMITED);
    await user.click(press('Try again'));
    await waitFor(() => expect(server.to(SCAN)).toHaveLength(2));
    await heading(LIMITED);
    server.answers[SCAN] = told('READY');
    await user.click(press('Try again'));
    await heading('Enter the scratch code');
    expect(server.to(SCAN)[2].body).toMatchObject({ label: ascii.label });
});

test.each([
    ['no list', { [BUNDLE]: noConnection }], ['a damaged list', { [BUNDLE]: { status: 200, json: { ...bundle, manufacturers: 'none' } } }],
])('with %s the page says that the check did not work', async (_, answers) => {
    open(bundle, answers);
    await heading('The check did not work');
    expect(words()).toMatch(/There was no answer/);
});

test('without Web Crypto the page says that the check did not work', async () => {
    vi.spyOn(crypto, 'subtle', 'get').mockReturnValue(undefined as unknown as SubtleCrypto);
    open();
    await heading('The check did not work');
});

test.each([[429, 'TOO_MANY_REQUESTS'], [503, 'LEDGER_UNAVAILABLE'], [500, 'INTERNAL_ERROR']])('%i is an answer: no limited check', async (status, code) => {
    const { server } = open(bundle, { [SCAN]: refusal(status, code) });
    await heading('The check did not work');
    expect(server.to(BUNDLE)).toEqual([]);
});

test('a code that got no answer stays "Not confirmed yet", because it may be used', async () => {
    const { server, user } = open(bundle, { [SCAN]: told('READY'), [REDEEM]: noConnection });
    await user.type(await screen.findByLabelText('Scratch code'), 'ABCDEFGHJK');
    await user.click(press('Check this pack'));
    await heading('Not confirmed yet');
    expect(server.to(BUNDLE)).toEqual([]);
});

test('a limited check that ends after the buyer has left is not shown', async () => {
    const list = later<{ status: number; json: object }>();
    const { server } = open(bundle, { [BUNDLE]: () => list.promise });
    await waitFor(() => expect(server.to(BUNDLE)).toHaveLength(1));
    act(() => void window.dispatchEvent(new PopStateEvent('popstate')));
    await heading('Check a medicine pack');
    await act(async () => {
        list.settle({ status: 200, json: bundle });
        // Time for the signature, which is checked outside of this thread.
        await new Promise(done => setTimeout(done, 50));
    });
    await heading('Check a medicine pack');
});

test('nothing of the label is stored', async () => {
    open();
    await heading(LIMITED);
    expect(Object.keys(localStorage)).toEqual(['medishield-device']);
    expect(JSON.stringify([{ ...sessionStorage }, window.history.state, window.location.href])).not.toContain(ascii.label.slice(0, 20));
});

test.each([[false, 5_000], [true, 30_000]])('while the browser says that it has a connection: %s, a silent server gets %i ms', async (onLine, limit) => {
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(onLine);
    const limits = vi.spyOn(globalThis, 'setTimeout');
    const { server } = open();
    await heading(LIMITED);
    // Asked in both cases: a server on this computer answers without a connection.
    expect(server.to(SCAN)).toHaveLength(1);
    expect(limits.mock.calls.map(([, ms]) => ms)).toContain(limit);
});
