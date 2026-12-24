import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import { App } from '../../App';
import type { Schemas } from '../../api/client';
import { createQueryClient } from '../../api/queryClient';
import { type Answer, fakeApi, later, noConnection, person, refusal } from '../../test/fakeApi';
import { code, organisations, pack, shipment } from '../../test/trade';

const SEND = 'POST /shipments';
type Pack = Schemas['UnitOut'];
type User = ReturnType<typeof userEvent.setup>;

// Answers as the API does: by status, batch, limit and offset.
const stockOf = (packs: Pack[]) => ({ path }: { path: string }): Answer => {
    const query = new URLSearchParams(path.split('?')[1]);
    const from = Number(query.get('offset'));
    const fit = packs.filter(each => (!query.get('status') || each.status === query.get('status')) && (!query.get('batch_id') || each.batchId === query.get('batch_id')));
    return { status: 200, json: fit.slice(from, from + Number(query.get('limit'))) };
};

async function open(packs: Pack[], role = 'MANUFACTURER', answers: Parameters<typeof fakeApi>[0] = {}, url = '/stock') {
    window.history.replaceState(null, '', url);
    const server = fakeApi({
        'GET /auth/me': person(role), 'GET /units': stockOf(packs), 'GET /organisations': { status: 200, json: organisations() },
        [SEND]: { status: 201, json: shipment() }, 'GET /shipments': { status: 200, json: [] }, ...answers,
    });
    render(<App client={createQueryClient()}/>);
    await screen.findByRole('heading', { name: 'Stock' });
    if (packs.length) {
        await screen.findByRole('table');
    }
    return { server, user: userEvent.setup() };
}
const box = (number: number) => screen.getByRole<HTMLInputElement>('checkbox', { name: new RegExp(`^Select pack ${code(number)}`) });
const rowOf = (number: number) => screen.getByRole('link', { name: code(number) }).closest('tr')!;
const count = () => screen.getByText(/ of 100 selected$/).textContent;
// The packs in the window, by the names of their buttons.
const listed = () => within(screen.getByRole('list', { name: 'Packs in this shipment' })).getAllByRole('button').map(each => each.getAttribute('aria-label')!.replace('Remove pack ', ''));
const all = () => screen.getByRole<HTMLInputElement>('checkbox', { name: 'Select all on this page' });
const leaving = () => screen.queryByRole('dialog', { name: 'Leave this page?' });
const shipButton = () => screen.getByRole('button', { name: 'Ship selected' });

async function send(user: User) {
    await user.click(shipButton());
    const dialog = within(await screen.findByRole('dialog', { name: /^Ship/ }));
    await user.selectOptions(await dialog.findByLabelText('Receiver'), 'DISTRIBUTORMSP');
    await user.click(dialog.getByRole('button', { name: 'Ship' }));
    return dialog;
}

test('each state has a plain name, and a recall is shown beside it', async () => {
    const states = ['REGISTERED', 'IN_TRANSIT', 'AT_DISTRIBUTOR', 'AT_PHARMACY', 'SOLD', 'REDEEMED'];
    await open([...states.map((status, at) => pack(at, { status })), pack(6, { pending: true }), pack(7, { recalled: true, status: 'SOLD' })], 'REGULATOR');
    const names = ['Registered', 'In transit', 'At distributor', 'At pharmacy', 'Sold', 'Redeemed', 'Waiting for ledger'];
    names.forEach((name, at) => expect(rowOf(at).textContent).toContain(name));
    expect(rowOf(6).textContent).not.toContain('Registered');
    expect(rowOf(7).textContent).toMatch(/Recalled.*Sold/);
    expect(document.body.textContent).not.toMatch(/AT_|IN_TRANSIT/);
});

test('the code comes first with its state, and leads to the history of the pack', async () => {
    await open([pack(1)]);
    const [, cell] = within(rowOf(1)).getAllByRole('cell');
    expect(cell.textContent).toContain(code(1));
    // For a phone, where a column of its own would be out of sight.
    expect(cell.textContent).toContain('Registered');
    expect(screen.getByRole('link', { name: code(1) }).getAttribute('href')).toBe(`/packs/${code(1)}`);
});

test.each<[string, string, Partial<Pack>, RegExp | null]>([
    ['MANUFACTURER', 'registered', {}, null],
    // The contract asks for the expiry date only when a pack is made or sold.
    ['MANUFACTURER', 'expired', { expiryDate: '2020-01-01' }, null],
    ['MANUFACTURER', 'waiting', { pending: true }, /earlier change/],
    ['MANUFACTURER', 'recalled', { recalled: true }, /recalled/i],
    ['MANUFACTURER', 'in transit', { status: 'IN_TRANSIT' }, /already in a shipment/],
    ['MANUFACTURER', 'held by another', { ownerMsp: 'OTHERMSP' }, /another organisation/],
    ['DISTRIBUTOR', 'at the distributor', { status: 'AT_DISTRIBUTOR', ownerMsp: 'DISTRIBUTORMSP' }, null],
    ['DISTRIBUTOR', 'registered', { status: 'REGISTERED', ownerMsp: 'DISTRIBUTORMSP' }, /Only packs with the state "At distributor"/],
])('for a %s a pack that is %s can be selected, or the row says why not', async (role, _, more, why) => {
    const { user } = await open([pack(1, more)], role);
    expect(box(1).disabled).toBe(why !== null);
    if (why) {
        expect(rowOf(1).textContent).toMatch(why);
        expect(box(1).getAttribute('aria-label')).toMatch(why);
    }
    await user.click(box(1));
    expect(count()).toBe(`${why ? 0 : 1} of 100 selected`);
});

test.each(['PHARMACY', 'REGULATOR'])('a %s ships nothing', async role => {
    await open([pack(1, { status: 'AT_PHARMACY', ownerMsp: 'PHARMACYMSP' })], role);
    expect(screen.queryByRole('checkbox')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Ship selected' })).toBeNull();
    // Only the regulator sees packs of others.
    expect(screen.queryByText('Held by') !== null).toBe(role === 'REGULATOR');
    if (role === 'REGULATOR') {
        await screen.findByText('pharmacy company');
    }
});

test('the selection lasts across pages and filters, is counted, and can be cleared', async () => {
    const { user } = await open([...Array(60).keys()].map(at => pack(at, at === 59 ? { status: 'IN_TRANSIT' } : {})));
    await user.click(box(3));
    await user.click(screen.getByRole('button', { name: 'Next' }));
    await user.click(await screen.findByRole('checkbox', { name: new RegExp(code(55)) }));
    await user.selectOptions(screen.getByLabelText('State'), 'IN_TRANSIT');
    await waitFor(() => expect(screen.getAllByRole('row')).toHaveLength(2));
    expect(count()).toBe('2 of 100 selected');
    await user.selectOptions(screen.getByLabelText('State'), '');
    await waitFor(() => expect(box(3).checked).toBe(true));
    await user.click(box(3));
    expect(count()).toBe('1 of 100 selected');
    await user.click(screen.getByRole('button', { name: 'Clear' }));
    expect(count()).toBe('0 of 100 selected');
});

// About 100 clicks take longer than the usual 5 seconds on a busy computer.
test('the 101st pack cannot be ticked, and the page says why', async () => {
    const { user } = await open([...Array(103).keys()].map(at => pack(at)));
    for (let page = 1; page <= 2; page++) {
        screen.getAllByRole('checkbox', { name: /^Select pack/ }).forEach(each => fireEvent.click(each));
        await user.click(screen.getByRole('button', { name: 'Next' }));
        await screen.findByRole('checkbox', { name: new RegExp(code(page * 50)) });
    }
    expect(count()).toBe('100 of 100 selected');
    expect(box(101).disabled).toBe(true);
    expect(document.getElementById(box(101).getAttribute('aria-describedby')!)!.textContent).toMatch(/at most 100 packs/);
    // One less, and there is room again.
    await user.click(screen.getByRole('button', { name: 'Previous' }));
    await user.click(await screen.findByRole('checkbox', { name: new RegExp(code(60)) }));
    expect(screen.queryByText(/at most 100 packs/)).toBeNull();
}, 20_000);

test('the batch of a row filters the list, is shown by its number, and "back" and the button undo it', async () => {
    const { server, user } = await open([pack(1), pack(2, { batchId: 'batch-2', batchNo: 'EX-014' })], 'DISTRIBUTOR');
    await user.click(screen.getByRole('link', { name: /EX-014/ }));
    await waitFor(() => expect(screen.queryByRole('link', { name: code(1) })).toBeNull());
    expect(server.to('GET /units').at(-1)!.path).toContain('batch_id=batch-2');
    expect(screen.getByText('Only batch EX-014')).toBeDefined();
    // Also when no row is left to say it.
    await user.selectOptions(screen.getByLabelText('State'), 'SOLD');
    await screen.findByText('No pack fits these filters.');
    expect(screen.getByText('Only batch EX-014')).toBeDefined();
    await user.click(screen.getByRole('button', { name: 'Show all batches' }));
    await waitFor(() => expect(window.location.search).toBe('?status=SOLD'));
    act(() => window.history.back());
    await screen.findByRole('link', { name: code(1) });
});

test('a filter whose number is not known is still shown and can be cleared', async () => {
    await open([], 'DISTRIBUTOR', {}, '/stock?batch_id=batch-9');
    await screen.findByText('No pack fits these filters.');
    expect(screen.getByText('Only one batch')).toBeDefined();
});

test('a list that cannot be read, and an empty one', async () => {
    const { server, user } = await open([], 'PHARMACY', { 'GET /units': refusal(503, 'DATABASE_UNAVAILABLE') });
    await screen.findByText('The newest data could not be read');
    server.answers['GET /units'] = { status: 200, json: [] };
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    await screen.findByText('No packs yet.');
});

test('nothing is shipped without a pack', async () => {
    const { user } = await open([pack(1)]);
    expect(shipButton().getAttribute('aria-disabled')).toBe('true');
    await user.click(shipButton());
    expect(screen.queryByRole('dialog')).toBeNull();
});

test.each([[201, 'The shipment is made.'], [202, 'Waiting for ledger']])(
    'answer %i: the form lists the packs, sends them once with a key, and the selection is emptied', async (status, words) => {
        const answer = later<Answer>();
        const { server, user } = await open([pack(1), pack(2), pack(3)], 'MANUFACTURER', { [SEND]: () => answer.promise });
        await user.click(box(2));
        await user.click(box(1));
        await user.click(shipButton());
        const dialog = within(await screen.findByRole('dialog', { name: 'Ship 2 packs' }));
        expect(listed()).toEqual([code(1), code(2)]);
        expect(within(await dialog.findByLabelText('Receiver')).getAllByRole('option').map(option => option.textContent))
            .toEqual(['Choose a receiver', 'distributor company']);
        await user.click(dialog.getByRole('button', { name: 'Ship' }));
        expect(dialog.getByText('Choose a receiver.')).toBeDefined();
        expect(server.to(SEND)).toHaveLength(0);
        await user.selectOptions(dialog.getByLabelText('Receiver'), 'DISTRIBUTORMSP');
        await user.type(dialog.getByLabelText(/^Note/), ' two boxes ');
        const button = dialog.getByRole('button', { name: 'Ship' });
        fireEvent.click(button);
        fireEvent.click(button);
        await act(async () => answer.settle({ status, json: shipment({ pending: status === 202 }) }));
        await screen.findByText(words);
        expect(server.to(SEND)).toHaveLength(1);
        expect(server.to(SEND)[0].body).toEqual({ toMsp: 'DISTRIBUTORMSP', unitCodes: [code(1), code(2)], note: 'two boxes' });
        expect(server.to(SEND)[0].headers.get('Idempotency-Key')).toMatch(/^[0-9a-f-]{36}$/);
        expect(screen.queryByRole('dialog')).toBeNull();
        expect(count()).toBe('0 of 100 selected');
        expect(server.to('GET /units').length).toBeGreaterThan(1);

        // The next shipment starts with its own packs and an empty form.
        await user.click(box(3));
        await user.click(shipButton());
        const next = within(await screen.findByRole('dialog', { name: 'Ship 1 pack' }));
        expect(listed()).toEqual([code(3)]);
        expect(next.getByLabelText(/^Note/)).toHaveProperty('value', '');
    });

test('a refusal is explained, the selection stays, and a pack that has changed can be unticked', async () => {
    const { server, user } = await open([pack(1), pack(2)], 'MANUFACTURER', { [SEND]: refusal(409, 'CHANGE_PENDING') });
    await user.click(box(1));
    await user.click(box(2));
    server.answers['GET /units'] = stockOf([pack(1, { pending: true }), pack(2)]);
    const dialog = await send(user);
    await dialog.findByText(/earlier change is still waiting/);
    expect(dialog.getAllByRole('listitem')).toHaveLength(2);
    await user.click(dialog.getByRole('button', { name: 'Close' }));
    expect(count()).toBe('2 of 100 selected');
    await waitFor(() => expect(rowOf(1).textContent).toContain('Waiting for ledger'));
    await user.click(box(1));
    expect(count()).toBe('1 of 100 selected');
    expect(box(1).disabled).toBe(true);
});

test('while the outcome is unknown the selection cannot change, and leaving asks first', async () => {
    const { server, user } = await open([pack(1), pack(2)], 'MANUFACTURER', { [SEND]: noConnection });
    await user.click(box(1));
    const dialog = await send(user);
    await dialog.findByText('Outcome not known');
    await user.click(dialog.getByRole('button', { name: 'Close' }));
    expect(box(1).disabled && box(2).disabled).toBe(true);
    expect(screen.queryByRole('button', { name: 'Clear' })).toBeNull();
    await user.click(screen.getByRole('link', { name: 'Shipments' }));
    expect(screen.getByRole('dialog', { name: 'Leave this page?' })).toBeDefined();
    await user.click(screen.getByRole('button', { name: 'Stay on this page' }));
    server.answers[SEND] = { status: 201, json: shipment() };
    await user.click(screen.getByRole('button', { name: 'Ask again' }));
    await screen.findByText('The shipment is made.');
    expect(count()).toBe('0 of 100 selected');
    const [first, second] = server.to(SEND).map(({ headers }) => headers.get('Idempotency-Key'));
    expect(second).toBe(first);
});

test('after an outcome for the operator the packs are not offered for a second shipment', async () => {
    const { user } = await open([pack(1)], 'MANUFACTURER', { [SEND]: refusal(409, 'NOT_ON_LEDGER') });
    await user.click(box(1));
    const dialog = await send(user);
    await user.click(await dialog.findByRole('button', { name: 'I have noted this' }));
    expect(count()).toBe('0 of 100 selected');
});

test.each([
    ['SUSPENDED', /not approved by the regulator: distributor company/],
    [null, /did not answer, or has no record/],
])('receivers with the status %s are not offered, and the form says so', async (status, words) => {
    const { user } = await open([pack(1)], 'MANUFACTURER', { 'GET /organisations': { status: 200, json: organisations(status) } });
    await user.click(box(1));
    await user.click(shipButton());
    const dialog = within(await screen.findByRole('dialog', { name: 'Ship 1 pack' }));
    await dialog.findByText(words);
    expect(dialog.queryByLabelText('Receiver')).toBeNull();
});

test('a distributor ships to a pharmacy only', async () => {
    const { user } = await open([pack(1, { status: 'AT_DISTRIBUTOR', ownerMsp: 'DISTRIBUTORMSP' })], 'DISTRIBUTOR');
    await user.click(box(1));
    await user.click(shipButton());
    const choice = await screen.findByLabelText('Receiver');
    expect(within(choice).getAllByRole('option').map(option => option.textContent)).toEqual(['Choose a receiver', 'pharmacy company']);
});

test('a note that is too long is stopped before sending', async () => {
    const { server, user } = await open([pack(1)]);
    await user.click(box(1));
    await user.click(shipButton());
    await user.selectOptions(await screen.findByLabelText('Receiver'), 'DISTRIBUTORMSP');
    fireEvent.change(screen.getByLabelText(/^Note/), { target: { value: 'x'.repeat(501) } });
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Ship' }));
    expect(screen.getByText('Write at most 500 characters.')).toBeDefined();
    expect(server.to(SEND)).toHaveLength(0);
});

test('a receiver that is no longer approved is not sent, although it was chosen', async () => {
    const [distributor, ...others] = organisations();
    const second = { ...distributor, id: 'org-2', name: 'second distributor', mspId: 'SECONDMSP' };
    const { server, user } = await open([pack(1)], 'MANUFACTURER', {
        [SEND]: refusal(409, 'ORG_NOT_APPROVED'), 'GET /organisations': { status: 200, json: [distributor, second, ...others] },
    });
    await user.click(box(1));
    await user.click(shipButton());
    const dialog = within(await screen.findByRole('dialog', { name: 'Ship 1 pack' }));
    await user.selectOptions(await dialog.findByLabelText('Receiver'), 'SECONDMSP');
    server.answers['GET /organisations'] = { status: 200, json: [distributor, { ...second, ledgerStatus: 'SUSPENDED' }, ...others] };
    await user.click(dialog.getByRole('button', { name: 'Ship' }));
    await dialog.findByText(/not approved by the regulator: second distributor/);
    expect(dialog.getByLabelText('Receiver')).toHaveProperty('value', '');
    await user.click(dialog.getByRole('button', { name: 'Ship' }));
    expect(dialog.getByText('Choose a receiver.')).toBeDefined();
    expect(server.to(SEND)).toHaveLength(1);
});

test('a receiver whose status is not known is named, although others can be chosen', async () => {
    const [distributor, ...others] = organisations();
    const unknown = { ...distributor, id: 'org-2', name: 'second distributor', mspId: 'SECONDMSP', ledgerStatus: null };
    const { user } = await open([pack(1)], 'MANUFACTURER', { 'GET /organisations': { status: 200, json: [distributor, unknown, ...others] } });
    await user.click(box(1));
    await user.click(shipButton());
    await screen.findByLabelText('Receiver');
    expect(screen.getByText(/second distributor/).closest('[role=status]')!.textContent).toMatch(/did not answer, or has no record/);
});

test('packs can be removed in the window; the focus stays near, and without packs the window closes', async () => {
    const { user } = await open([pack(1), pack(2), pack(3)]);
    for (const number of [1, 2, 3]) {
        await user.click(box(number));
    }
    await user.click(shipButton());
    const remove = (number: number) => screen.getByRole('button', { name: `Remove pack ${code(number)}` });
    await screen.findByLabelText('Receiver');
    await user.click(remove(2));
    expect(listed()).toEqual([code(1), code(3)]);
    expect(document.activeElement).toBe(remove(3));
    await user.click(remove(3));
    expect(document.activeElement).toBe(remove(1));
    expect(screen.getByRole('dialog', { name: 'Ship 1 pack' })).toBeDefined();
    await user.click(remove(1));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(count()).toBe('0 of 100 selected');
});

test('a double click removes one pack, although the next one moves under the pointer', async () => {
    const { user } = await open([pack(1), pack(2), pack(3)]);
    for (const number of [1, 2, 3]) {
        await user.click(box(number));
    }
    await user.click(shipButton());
    await screen.findByLabelText('Receiver');
    const first = () => screen.getAllByRole('button', { name: /^Remove pack/ })[0];
    // The browser counts the clicks at one place in "detail".
    fireEvent.click(first(), { detail: 1 });
    fireEvent.click(first(), { detail: 2 });
    expect(listed()).toEqual([code(2), code(3)]);
    // The keyboard always gives 0.
    first().focus();
    await user.keyboard('{Enter}');
    expect(listed()).toEqual([code(3)]);
});

test('steady quick clicks go on removing: only the second click of a double click is ignored', async () => {
    const { user } = await open([pack(1), pack(2), pack(3), pack(4)]);
    for (const number of [1, 2, 3, 4]) {
        await user.click(box(number));
    }
    await user.click(shipButton());
    await screen.findByLabelText('Receiver');
    const left = [];
    // The browser counts on as long as the clicks are quick and at one place.
    for (const detail of [1, 2, 3, 4]) {
        fireEvent.click(screen.getAllByRole('button', { name: /^Remove pack/ })[0], { detail });
        left.push(listed().length);
    }
    expect(left).toEqual([3, 3, 2, 1]);
});

test('no pack can be removed while the shipment is being sent', async () => {
    const { user } = await open([pack(1)], 'MANUFACTURER', { [SEND]: () => later<Answer>().promise });
    await user.click(box(1));
    await send(user);
    expect(screen.getByRole('button', { name: /^Remove pack/ }).matches(':disabled')).toBe(true);
});

test('buttons that remove themselves pass the focus on', async () => {
    const { user } = await open([pack(1), pack(2, { batchId: 'batch-2', batchNo: 'EX-014' })]);
    await user.click(box(1));
    await user.click(screen.getByRole('button', { name: 'Clear' }));
    const focused = () => document.activeElement === document.body ? 'nothing' : document.activeElement!.textContent;
    expect(focused()).toContain('0 of 100 selected');
    await user.click(screen.getByRole('link', { name: /EX-014/ }));
    await screen.findByText('Only batch EX-014');
    await waitFor(() => expect(focused()).toContain('Only batch EX-014'));
    await user.click(screen.getByRole('button', { name: 'Show all batches' }));
    await waitFor(() => expect(focused()).toContain('To see one batch only'));
});

test('an unknown state in the address counts as all states', async () => {
    const { server } = await open([pack(1)], 'MANUFACTURER', {}, '/stock?status=LOST');
    expect(server.to('GET /units')[0].path).not.toContain('status');
    expect(screen.getByLabelText('State')).toHaveProperty('value', '');
});

test('a batch in the address that the API refuses can be taken away', async () => {
    const { user } = await open([], 'MANUFACTURER', {
        'GET /units': call => call.path.includes('batch_id') ? refusal(400, 'INVALID_INPUT') : stockOf([pack(1)])(call),
    }, '/stock?batch_id=x');
    await screen.findByText('The newest data could not be read');
    await user.click(screen.getByRole('button', { name: 'Show all batches' }));
    await screen.findByRole('link', { name: code(1) });
});

test('"Select all" takes the packs of this page that can be shipped, and knows all, some and none', async () => {
    const { user } = await open([pack(1), pack(2), pack(3, { pending: true })]);
    expect([all().checked, all().indeterminate]).toEqual([false, false]);
    await user.click(box(1));
    expect([all().checked, all().indeterminate]).toEqual([false, true]);
    await user.click(all());
    expect(count()).toBe('2 of 100 selected');
    expect([all().checked, all().indeterminate]).toEqual([true, false]);
    expect(box(3).checked).toBe(false);
    await user.click(all());
    expect(count()).toBe('0 of 100 selected');
});

test('"Select all" stops at 100 packs and says so', async () => {
    const { user } = await open([...Array(160).keys()].map(at => pack(at)));
    const next = async (first: number) => {
        await user.click(screen.getByRole('button', { name: 'Next' }));
        await screen.findByRole('checkbox', { name: new RegExp(code(first)) });
    };
    await user.click(box(0));
    await next(50);
    await user.click(all());
    await next(100);
    await user.click(all());
    expect(count()).toBe('100 of 100 selected');
    expect([all().checked, all().indeterminate]).toEqual([false, true]);
    expect(screen.getByText(/at most 100 packs/)).toBeDefined();
    // Nothing of the last page is selected and nothing fits.
    await next(150);
    expect(all().disabled).toBe(true);
    expect(document.getElementById(all().getAttribute('aria-describedby')!)!.textContent).toMatch(/at most 100 packs/);
});

test('"Select all" is off when no pack of the page can be shipped', async () => {
    await open([pack(1, { recalled: true })]);
    expect(all().disabled).toBe(true);
});

test('leaving with selected packs asks first; a filter does not ask, and neither does a finished shipment', async () => {
    const { user } = await open([pack(1), pack(2)]);
    await user.click(box(1));
    await user.selectOptions(screen.getByLabelText('State'), 'REGISTERED');
    expect(leaving()).toBeNull();
    await user.click(await screen.findByRole('link', { name: code(1) }));
    expect(leaving()!.textContent).toMatch(/selected 1 pack.*selection is lost/);
    await user.click(screen.getByRole('button', { name: 'Stay on this page' }));
    expect(count()).toBe('1 of 100 selected');
    await send(user);
    await screen.findByText('The shipment is made.');
    await user.click(screen.getByRole('link', { name: 'Shipments' }));
    await screen.findByRole('heading', { name: 'Shipments' });
    expect(leaving()).toBeNull();
});

test('a pack past its expiry date says so and can still be shipped; the last day is good', async () => {
    await open([pack(1, { expiryDate: '2020-01-01' }), pack(2, { expiryDate: new Date().toISOString().slice(0, 10) })]);
    expect(rowOf(1).textContent).toContain('Expired');
    expect(rowOf(2).textContent).not.toContain('Expired');
    expect(box(1).disabled).toBe(false);
});

test('an unread status is not called a refusal', async () => {
    const { user } = await open([pack(1)], 'MANUFACTURER', { 'GET /organisations': { status: 200, json: organisations(null) } });
    await user.click(box(1));
    await user.click(shipButton());
    await screen.findByText('There is no distributor to choose at the moment.');
    expect(screen.getByRole('dialog').textContent).not.toMatch(/can receive|not approved/);
});

test('the same packs can be shipped again after a shipment that waited was rejected, as a new shipment', async () => {
    const { server, user } = await open([pack(1), pack(2)], 'MANUFACTURER', { [SEND]: { status: 202, json: shipment({ pending: true }) } });
    await user.click(box(1));
    await user.click(box(2));
    server.answers['GET /units'] = stockOf([pack(1, { pending: true }), pack(2, { pending: true })]);
    await send(user);
    await screen.findByText(/has not confirmed this yet/);
    await waitFor(() => expect(box(1).disabled).toBe(true));
    // The ledger took it, and the receiver rejected it. The packs are back.
    server.answers['GET /units'] = stockOf([pack(1), pack(2)]);
    await act(async () => void window.dispatchEvent(new Event('visibilitychange')));
    await waitFor(() => expect(box(1).disabled).toBe(false));
    expect(screen.getByText(/has not confirmed this yet/)).toBeDefined();
    server.answers[SEND] = { status: 201, json: shipment() };
    await user.click(box(2));
    await user.click(box(1));
    await send(user);
    await screen.findByText('The shipment is made.');
    const [first, second] = server.to(SEND);
    expect(second.body).toEqual(first.body);
    expect(second.headers.get('Idempotency-Key')).not.toBe(first.headers.get('Idempotency-Key'));
});
