import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import { App } from '../../App';
import type { Schemas } from '../../api/client';
import { createQueryClient } from '../../api/queryClient';
import { type Answer, fakeApi, later, noConnection, person, refusal, signedOut } from '../../test/fakeApi';
import { code, organisations, shipment } from '../../test/trade';

const ID = shipment().id;
const GET = `GET /shipments/${ID}`;
const ACCEPT = `POST /shipments/${ID}/accept`;
const REJECT = `POST /shipments/${ID}/reject`;
const CANCEL = `POST /shipments/${ID}/cancel`;
type Shipment = Schemas['ShipmentDetailOut'];
type User = ReturnType<typeof userEvent.setup>;
const answer = (more: Partial<Shipment> = {}): Answer => ({ status: 200, json: shipment(more) });
const waiting: Answer = { status: 202, json: shipment({ pending: true }) };

async function open(role = 'DISTRIBUTOR', answers: Parameters<typeof fakeApi>[0] = {}) {
    window.history.replaceState(null, '', `/shipments/${ID}`);
    const server = fakeApi({
        'GET /auth/me': person(role), [GET]: answer(), 'GET /organisations': { status: 200, json: organisations() },
        'GET /shipments': { status: 200, json: [] }, ...answers,
    });
    render(<App client={createQueryClient()}/>);
    await screen.findByText('Shipment ID');
    return { server, user: userEvent.setup() };
}
const button = (name: string) => screen.queryByRole('button', { name });
const offered = () => ['Accept', 'Reject', 'Cancel shipment'].filter(button);
const dialog = () => within(screen.getByRole('dialog'));

async function accept(user: User) {
    await user.click(button('Accept')!);
    await user.click(dialog().getByRole('button', { name: 'Accept 2 packs' }));
}
async function reject(user: User, reason: string) {
    await user.click(button('Reject')!);
    await user.type(dialog().getByLabelText('Reason'), reason);
    await user.click(dialog().getByRole('button', { name: 'Reject shipment' }));
}

test.each<[string, Partial<Shipment>, string[]]>([
    ['DISTRIBUTOR', {}, ['Accept', 'Reject']],
    ['MANUFACTURER', {}, ['Cancel shipment']],
    ['REGULATOR', {}, []],
    ['DISTRIBUTOR', { pending: true }, []],
    ['MANUFACTURER', { pending: true }, []],
    ['DISTRIBUTOR', { status: 'ACCEPTED' }, []],
    ['DISTRIBUTOR', { status: 'REJECTED' }, []],
    ['MANUFACTURER', { status: 'CANCELLED' }, []],
])('a %s with a shipment %o is offered %o', async (role, more, actions) => {
    await open(role, { [GET]: answer(more) });
    expect(offered()).toEqual(actions);
    expect(!!screen.queryByText('Waiting for ledger', { selector: 'p' })).toBe(!!more.pending);
});

test('the page shows the parties, the packs, the note and the reason', async () => {
    await open('MANUFACTURER', { [GET]: answer({ status: 'REJECTED', note: 'two boxes', decisionReason: 'one box was open', decidedAt: '2026-12-24T09:00:00Z' }) });
    await screen.findByText('distributor company');
    for (const text of ['manufacturer company', 'two boxes', 'one box was open', 'Rejected', code(1), code(2)]) {
        expect(screen.getByText(text)).toBeDefined();
    }
    expect(screen.getByRole('link', { name: code(1) }).getAttribute('href')).toBe(`/packs/${code(1)}`);
});

test('a reason that the ledger does not have yet is marked as such', async () => {
    await open('MANUFACTURER', { [GET]: answer({ pending: true, decisionReason: 'one box was open' }) });
    expect(screen.getByText('Reason, not on the ledger yet')).toBeDefined();
});

test('the packs of an open shipment are not the receiver\'s, so they lead to no history', async () => {
    await open('DISTRIBUTOR');
    expect(screen.getByText(code(1))).toBeDefined();
    expect(screen.queryByRole('link', { name: code(1) })).toBeNull();
});

test('accepting asks once with the number of packs, sends once, and shows the new state', async () => {
    const reply = later<Answer>();
    const { server, user } = await open('DISTRIBUTOR', { [ACCEPT]: () => reply.promise });
    await user.click(button('Accept')!);
    expect(screen.getByRole('dialog', { name: 'Accept 2 packs?' })).toBeDefined();
    expect(server.to(ACCEPT)).toHaveLength(0);
    const yes = dialog().getByRole('button', { name: 'Accept 2 packs' });
    fireEvent.click(yes);
    fireEvent.click(yes);
    server.answers[GET] = answer({ status: 'ACCEPTED' });
    await act(async () => reply.settle(answer({ status: 'ACCEPTED' })));
    await screen.findByText('The packs are accepted.');
    expect(server.to(ACCEPT)).toHaveLength(1);
    expect(server.to(ACCEPT)[0].headers.get('Idempotency-Key')).toMatch(/^[0-9a-f-]{36}$/);
    await screen.findByText('Accepted');
    expect(offered()).toEqual([]);
    // The button that opened the question is gone. The heading has the focus, not nothing.
    expect(document.activeElement!.textContent).toContain('Shipment 3f2a9c1b');
});

test('after an answer nothing is offered while the shipment is still being read again', async () => {
    const read = later<Answer>();
    const { server, user } = await open('DISTRIBUTOR', { [ACCEPT]: waiting });
    server.answers[GET] = () => read.promise;
    await accept(user);
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(offered()).toEqual([]);
    await act(async () => read.settle(answer({ pending: true })));
    // One notice, not one for the write and one for the shipment.
    expect(screen.getAllByText('Waiting for ledger', { selector: 'p' })).toHaveLength(1);
    // Settled by the operator without having been done: it can be answered again.
    server.answers[GET] = answer();
    await user.click(button('Look again')!);
    await waitFor(() => expect(offered()).toEqual(['Accept', 'Reject']));
    expect(screen.queryByText('Waiting for ledger', { selector: 'p' })).toBeNull();
});

test('a second person was faster: the reason is shown and the page shows the true state', async () => {
    const { server, user } = await open('DISTRIBUTOR', { [ACCEPT]: refusal(409, 'INVALID_STATE') });
    server.answers[GET] = answer({ status: 'CANCELLED', decisionReason: 'sent by mistake' });
    await accept(user);
    await screen.findByText(/not possible in the present state/);
    await screen.findByText('Cancelled');
    expect(screen.getByText('sent by mistake')).toBeDefined();
    expect(offered()).toEqual([]);
    // The question is over, and the reason is still on the page.
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByText(/not possible in the present state/)).toBeDefined();
});

test('a refusal because another change is waiting: once that is settled, the old question does not come back', async () => {
    const { server, user } = await open('DISTRIBUTOR', { [ACCEPT]: refusal(409, 'CHANGE_PENDING') });
    server.answers[GET] = answer({ pending: true });
    await accept(user);
    await screen.findByRole('button', { name: 'Look again' });
    expect(screen.getByText(/earlier change is still waiting/)).toBeDefined();
    server.answers[GET] = answer();
    await user.click(button('Look again')!);
    await waitFor(() => expect(offered()).toEqual(['Accept', 'Reject']));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.queryByText(/earlier change is still waiting/)).toBeNull();
});

test('recalled packs cannot be accepted: the reason is shown, and rejecting is still possible', async () => {
    const { user } = await open('DISTRIBUTOR', { [ACCEPT]: refusal(409, 'RECALLED') });
    await accept(user);
    await dialog().findByText(/batch is recalled/);
    await user.click(dialog().getByRole('button', { name: 'Close' }));
    expect(offered()).toEqual(['Accept', 'Reject']);
});

test.each([['', 'Write a reason.'], ['   ', 'Write a reason.'], ['x'.repeat(501), 'Write at most 500 characters.']])(
    'a reason of the wrong length is not sent', async (reason, words) => {
        const { server, user } = await open('DISTRIBUTOR', { [REJECT]: answer({ status: 'REJECTED' }) });
        await user.click(button('Reject')!);
        fireEvent.change(dialog().getByLabelText('Reason'), { target: { value: reason } });
        await user.click(dialog().getByRole('button', { name: 'Reject shipment' }));
        expect(dialog().getByText(words)).toBeDefined();
        expect(document.activeElement).toBe(dialog().getByLabelText('Reason'));
        expect(server.to(REJECT)).toHaveLength(0);
    });

test('rejecting and cancelling send the reason', async () => {
    const { server, user } = await open('DISTRIBUTOR', { [REJECT]: answer({ status: 'REJECTED' }) });
    server.answers[GET] = answer({ status: 'REJECTED' });
    await reject(user, ' one box was open ');
    await screen.findByText('The shipment is rejected.');
    expect(server.to(REJECT)[0].body).toEqual({ reason: 'one box was open' });
});

test('the sender cancels with a reason', async () => {
    const { server, user } = await open('MANUFACTURER', { [CANCEL]: answer({ status: 'CANCELLED' }) });
    server.answers[GET] = answer({ status: 'CANCELLED' });
    await user.click(button('Cancel shipment')!);
    await user.type(dialog().getByLabelText('Reason'), 'wrong packs');
    await user.click(dialog().getByRole('button', { name: 'Cancel shipment' }));
    await screen.findByText('The shipment is cancelled.');
    expect(server.to(CANCEL)[0].body).toEqual({ reason: 'wrong packs' });
});

test('while nobody knows whether the packs were accepted they cannot be rejected', async () => {
    const { server, user } = await open('DISTRIBUTOR', { [ACCEPT]: noConnection });
    await accept(user);
    await dialog().findByText('Outcome not known');
    await user.click(dialog().getByRole('button', { name: 'Close' }));
    expect(button('Reject')).toBeNull();
    await user.click(screen.getByRole('link', { name: 'Stock' }));
    expect(screen.getByRole('dialog', { name: 'Leave this page?' })).toBeDefined();
    await user.click(screen.getByRole('button', { name: 'Stay on this page' }));

    // It had been done. The question stays until it is answered, whatever the shipment says.
    server.answers[GET] = answer({ status: 'ACCEPTED' });
    await user.click(button('Ask again')!);
    await screen.findByText('Accepted');
    expect(button('Ask again')).toBeDefined();
    server.answers[ACCEPT] = answer({ status: 'ACCEPTED' });
    await user.click(button('Ask again')!);
    await screen.findByText('The packs are accepted.');
    const keys = server.to(ACCEPT).map(({ headers }) => headers.get('Idempotency-Key'));
    expect(keys).toHaveLength(3);
    expect(new Set(keys).size).toBe(1);
});

test('a shipment between others shows the answer of the API and the way back', async () => {
    window.history.replaceState(null, '', `/shipments/${ID}`);
    fakeApi({ 'GET /auth/me': person('PHARMACY'), [GET]: refusal(404, 'NOT_FOUND'), 'GET /organisations': { status: 200, json: [] } });
    render(<App client={createQueryClient()}/>);
    await screen.findByText(/not found, or your organisation may not see it/);
    expect(screen.getByRole('link', { name: 'All shipments' }).getAttribute('href')).toBe('/shipments');
});

test('without the names of the organisations their IDs are shown', async () => {
    await open('DISTRIBUTOR', { 'GET /organisations': refusal(503, 'DATABASE_UNAVAILABLE') });
    expect(screen.getByText('MANUFACTURERMSP')).toBeDefined();
});

const NOT_READ = refusal(503, 'DATABASE_UNAVAILABLE');
// What the browser does when the user comes back to the window.
const comeBack = () => act(async () => void window.dispatchEvent(new Event('visibilitychange')));

test.each<[string, Answer]>([['waits', waiting], ['is refused', refusal(409, 'CONFLICT')], ['is for the operator', refusal(409, 'NOT_ON_LEDGER')]])(
    'when an answer %s and the shipment cannot be read again, nothing is offered until it can', async (_, result) => {
        const { server, user } = await open('DISTRIBUTOR', { [ACCEPT]: result });
        server.answers[GET] = NOT_READ;
        await accept(user);
        await screen.findAllByText(/newest (data|state).*could not be read/i);
        if (button('I have noted this')) {
            await user.click(button('I have noted this')!);
        } else if (screen.queryByRole('dialog')) {
            // The window stays, with a button that sends nothing.
            fireEvent.click(dialog().getByRole('button', { name: 'Accept 2 packs' }));
            await user.click(button('Close')!);
        } else {
            await user.click(button('Look again')!);
        }
        await screen.findByText('The newest data could not be read');
        expect(server.to(ACCEPT)).toHaveLength(1);
        expect(offered()).toEqual([]);
        server.answers[GET] = answer();
        await user.click(button('Try again')!);
        await waitFor(() => expect(offered()).toEqual(['Accept', 'Reject']));
    });

test('after a refusal the window can read the shipment again and then send with the same content', async () => {
    const { server, user } = await open('DISTRIBUTOR', { [REJECT]: refusal(409, 'CONFLICT') });
    server.answers[GET] = NOT_READ;
    await reject(user, 'one box was open');
    server.answers[GET] = answer();
    await user.click(await dialog().findByRole('button', { name: 'Read again' }));
    await waitFor(() => expect(dialog().queryByRole('button', { name: 'Read again' })).toBeNull());
    await user.click(dialog().getByRole('button', { name: 'Reject shipment' }));
    await waitFor(() => expect(server.to(REJECT)).toHaveLength(2));
});

test('a background read that fails does not take the window away while the user types', async () => {
    const { server, user } = await open();
    await user.click(button('Reject')!);
    await user.type(dialog().getByLabelText('Reason'), 'one box');
    server.answers[GET] = NOT_READ;
    await comeBack();
    await screen.findByText('The newest data could not be read');
    expect(dialog().getByLabelText('Reason')).toHaveProperty('value', 'one box');
});

test('a window whose action became impossible closes for good', async () => {
    const { server, user } = await open('DISTRIBUTOR', { [ACCEPT]: refusal(409, 'CHANGE_PENDING') });
    server.answers[GET] = answer({ pending: true });
    await accept(user);
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(screen.getByText(/earlier change is still waiting/)).toBeDefined();
    server.answers[GET] = answer();
    await comeBack();
    await waitFor(() => expect(offered()).toEqual(['Accept', 'Reject']));
    expect(screen.queryByRole('dialog')).toBeNull();
});

test.each<[string, Answer, string]>([['Look again', waiting, 'Look again'], ['I have noted this', refusal(409, 'NOT_ON_LEDGER'), 'I have noted this']])(
    '"%s" offers nothing on the old data while the shipment is still being read', async (_, result, name) => {
        const read = later<Answer>();
        const { server, user } = await open('DISTRIBUTOR', { [ACCEPT]: result });
        server.answers[GET] = () => read.promise;
        await accept(user);
        await user.click(await screen.findByRole('button', { name }));
        expect(offered()).toEqual([]);
        await act(async () => read.settle(answer()));
        await waitFor(() => expect(offered()).toEqual(['Accept', 'Reject']));
    });

test('opening the page does not take the focus', async () => {
    await open();
    expect(offered()).toHaveLength(2);
    expect(document.activeElement).toBe(document.body);
});

test('after a session that ended, a step that is no longer possible is not offered as "Send again"', async () => {
    const { server, user } = await open('DISTRIBUTOR', { [ACCEPT]: signedOut });
    server.answers[GET] = signedOut;
    await accept(user);
    const window = within(await screen.findByRole('dialog', { name: 'Your session has ended' }));
    server.answers['POST /auth/login'] = person('DISTRIBUTOR');
    server.answers[GET] = answer({ status: 'CANCELLED' });
    await user.type(window.getByLabelText('Password'), 'a-long-password-1');
    await user.click(window.getByRole('button', { name: 'Sign in' }));
    await screen.findByText('Cancelled');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(screen.getByText('Not done').closest('[role=alert]')!.textContent).toMatch(/not possible now/);
    expect(screen.queryByRole('button', { name: 'Send again' })).toBeNull();
    expect(server.to(ACCEPT)).toHaveLength(1);
});
