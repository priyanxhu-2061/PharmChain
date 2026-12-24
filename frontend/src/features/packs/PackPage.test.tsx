import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import { App } from '../../App';
import type { Schemas } from '../../api/client';
import { createQueryClient } from '../../api/queryClient';
import { fakeApi, person, refusal } from '../../test/fakeApi';
import { code, organisations } from '../../test/trade';

const CODE = code(1);
const GET = `GET /units/${CODE}/history`;
const entry = (status: string, ownerMsp: string, more: Partial<Schemas['HistoryEntryOut']> = {}): Schemas['HistoryEntryOut'] =>
    ({ txId: 'tx', timestamp: '2026-12-24T08:00:00Z', ownerMsp, status, shipmentId: null, ...more });
const history = (more: Partial<Schemas['HistoryOut']> = {}) => ({
    status: 200, json: { unitCode: CODE, recordMatches: true, entries: [entry('REGISTERED', 'MANUFACTURERMSP')], ...more },
});

function open(url: string, answers: Parameters<typeof fakeApi>[0] = {}, role = 'DISTRIBUTOR') {
    window.history.replaceState(null, '', url);
    const server = fakeApi({
        'GET /auth/me': person(role), [GET]: history(), 'GET /organisations': { status: 200, json: organisations() }, ...answers,
    });
    render(<App client={createQueryClient()}/>);
    return { server, user: userEvent.setup() };
}
const field = () => screen.findByLabelText('Pack code, or the text of its QR code');

test('the text of a QR code is read, and only the code goes into the address', async () => {
    const before = window.history.length;
    const { server, user } = open('/packs');
    const payload = btoa(JSON.stringify({ b: 'B', e: '2028-01-01', m: 'M', o: 'O', u: CODE, v: 1 })).replaceAll('=', '');
    // A scanner types the text and presses Enter.
    await user.type(await field(), `https://localhost:5173/verify#${payload}.SIGNATURE{Enter}`);
    await screen.findByText('matches the ledger', { exact: false });
    expect(window.location.href).toMatch(new RegExp(`/packs/${CODE}$`));
    expect(window.history.length).toBe(before + 1);
    const everywhere = JSON.stringify(server.calls.map(({ path }) => path)) + JSON.stringify(window.history.state) + document.title;
    expect(everywhere).not.toMatch(/SIGNATURE|verify/);
    expect(everywhere).not.toContain(payload);
});

test('something else is not looked up', async () => {
    const { server, user } = open('/packs');
    await user.type(await field(), 'https://example.com{Enter}');
    expect(screen.getByText(/neither a pack code.*nor the text of a MediShield QR code/)).toBeDefined();
    expect(document.activeElement).toBe(await field());
    expect(server.calls.some(({ path }) => path.startsWith('/units'))).toBe(false);
    expect(window.location.pathname).toBe('/packs');
});

test('an address without a valid code asks for nothing', async () => {
    const { server } = open('/packs/ABC');
    await screen.findByText(/This is not a pack code/);
    expect(server.calls.some(({ path }) => path.startsWith('/units'))).toBe(false);
});

test('the steps go from oldest to newest, with their holders and what a return means', async () => {
    const mine = 'DISTRIBUTORMSP';
    open(`/packs/${CODE}`, {
        [GET]: history({
            entries: [
                entry('REGISTERED', 'MANUFACTURERMSP'), entry('IN_TRANSIT', 'MANUFACTURERMSP', { shipmentId: 'shipment-1' }), entry('REGISTERED', 'MANUFACTURERMSP'),
                entry('IN_TRANSIT', 'MANUFACTURERMSP', { shipmentId: 'shipment-2' }), entry('AT_DISTRIBUTOR', mine), entry('IN_TRANSIT', mine, { shipmentId: 'shipment-3' }),
            ],
        }),
    });
    const list = await screen.findByRole('list', { name: 'Steps, oldest first' });
    await within(list).findAllByText(/manufacturer company/);
    const steps = within(list).getAllByRole('listitem');
    expect(steps.map(step => /Registered|In transit|At distributor/.exec(step.textContent!)![0]))
        .toEqual(['Registered', 'In transit', 'Registered', 'In transit', 'At distributor', 'In transit']);
    expect(steps[2].textContent).toMatch(/came back.*rejected or cancelled/);
    expect(steps[4].textContent).toContain('distributor company');
    expect(steps[4].textContent).not.toMatch(/came back/);
    // Only shipments that the own organisation sent or received can be opened.
    expect(steps.map(step => within(step).queryByRole('link')?.getAttribute('href') ?? null))
        .toEqual([null, null, null, '/shipments/shipment-2', null, '/shipments/shipment-3']);
});

test('the page says what the record does not prove', async () => {
    open(`/packs/${CODE}`);
    await screen.findByText(/times are stated by the organisation that submitted each step.*not proven/);
    expect(screen.getByText(/nothing about what is physically inside/)).toBeDefined();
    expect(document.body.textContent).not.toMatch(/genuine|authentic/i);
});

test.each<[boolean | null, string, string]>([
    [true, 'matches the ledger', 'status'], [false, 'DOES NOT MATCH the ledger', 'alert'], [null, 'could not be compared', 'status'],
])('recordMatches %s is said as "%s"', async (recordMatches, words, role) => {
    open(`/packs/${CODE}`, { [GET]: history({ recordMatches }) });
    expect((await screen.findByText(words, { exact: false })).closest('[role]')!.getAttribute('role')).toBe(role);
});

test('a pack of someone else gives the answer of the API and nothing more', async () => {
    const { user } = open(`/packs/${CODE}`, { [GET]: refusal(404, 'NOT_FOUND') });
    await screen.findByText(/not found, or your organisation may not see it/);
    expect(screen.queryByRole('list', { name: /Steps/ })).toBeNull();
    expect(document.body.textContent).not.toMatch(/the server's words|company|matches/i);
    await user.click(screen.getByRole('link', { name: 'Look up another pack' }));
    await field();
});

test('a ledger that does not answer can be asked again', async () => {
    const { server, user } = open(`/packs/${CODE}`, { [GET]: refusal(503, 'LEDGER_UNAVAILABLE') });
    await screen.findByText(/ledger does not answer/);
    server.answers[GET] = history();
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(screen.getByText('matches the ledger', { exact: false })).toBeDefined());
});

test.each([
    ['the text of a QR code', () => `https://localhost:5173/verify#${btoa(JSON.stringify({ u: CODE })).replaceAll('=', '')}.SIGNATURE`],
    ['small letters', () => CODE.toLowerCase()],
])('%s in the address is replaced by the plain code', async (_, text) => {
    const before = window.history.length;
    open(`/packs/${encodeURIComponent(text())}`);
    await screen.findByText('matches the ledger', { exact: false });
    expect(window.location.pathname).toBe(`/packs/${CODE}`);
    expect(window.location.href).not.toContain('SIGNATURE');
    expect(window.history.length).toBe(before);
});
