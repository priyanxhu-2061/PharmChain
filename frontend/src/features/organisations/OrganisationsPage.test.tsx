import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import { App } from '../../App';
import { createQueryClient } from '../../api/queryClient';
import { type Answer, fakeApi, later, noConnection, person, refusal } from '../../test/fakeApi';
import { organisations } from '../../test/trade';

const GET = 'GET /organisations';
const SUSPEND = 'POST /organisations/org-PHARMACY/suspend';
const APPROVE = 'POST /organisations/org-PHARMACY/approve';
const done: Answer = { status: 200, json: { organisationId: 'org-PHARMACY', status: 'COMMITTED', txId: 'tx' } };
const waiting: Answer = { status: 202, json: { organisationId: 'org-PHARMACY', status: 'PENDING', txId: null } };
// All approved, but the pharmacy with this status.
const listed = (status: string | null): Answer => ({ status: 200, json: organisations().map(each => each.role === 'PHARMACY' ? { ...each, ledgerStatus: status } : each) });

async function open(role = 'REGULATOR', answers: Parameters<typeof fakeApi>[0] = {}) {
    window.history.replaceState(null, '', '/organisations');
    const server = fakeApi({ 'GET /auth/me': person(role), [GET]: listed('APPROVED'), 'GET /batches': { status: 200, json: [] }, ...answers });
    render(<App client={createQueryClient()}/>);
    await screen.findByRole('table');
    return { server, user: userEvent.setup() };
}
const rowOf = (name: string) => screen.getByText(name, { selector: 'td *' }).closest('tr')!;
// The second column. On a phone the first one shows the same.
const statusOf = (name: string) => within(within(rowOf(name)).getAllByRole('cell')[1]);
const actions = () => within(screen.getByRole('table')).queryAllByRole('button').filter(each => each.ariaDisabled !== 'true').map(each => each.getAttribute('aria-label'));
const action = (name: RegExp) => screen.getByRole('button', { name });
const dialog = () => within(screen.getByRole('dialog'));

test.each(['MANUFACTURER', 'DISTRIBUTOR', 'PHARMACY'])('%s sees every organisation with its status and no buttons', async role => {
    await open(role, { [GET]: listed(null) });
    expect(screen.getAllByRole('row')).toHaveLength(5);
    expect(statusOf('manufacturer company').getByText('Approved')).toBeDefined();
    expect(statusOf('pharmacy company').getByText('Not known')).toBeDefined();
    expect(actions()).toEqual([]);
});

test.each<[string | null, string[]]>([
    ['APPROVED', ['Suspend distributor company', 'Suspend manufacturer company', 'Suspend pharmacy company']],
    ['PENDING', ['Suspend distributor company', 'Suspend manufacturer company', 'Approve pharmacy company']],
    ['SUSPENDED', ['Suspend distributor company', 'Suspend manufacturer company', 'Approve pharmacy company']],
    [null, ['Suspend distributor company', 'Suspend manufacturer company']],
])('the regulator is offered what the contract allows for %s, and nothing for itself', async (status, expected) => {
    await open('REGULATOR', { [GET]: listed(status) });
    expect(actions()).toEqual(expected);
});

test('suspending names the organisation and what follows, sends once, and shows the new status', async () => {
    const reply = later<Answer>();
    const { server, user } = await open('REGULATOR', { [SUSPEND]: () => reply.promise });
    await user.click(action(/^Suspend pharmacy/));
    expect(screen.getByRole('dialog', { name: 'Suspend pharmacy company?' }).textContent).toMatch(/no longer .*sell packs/);
    expect(server.to(SUSPEND)).toHaveLength(0);
    const yes = dialog().getByRole('button', { name: 'Suspend pharmacy company' });
    fireEvent.click(yes);
    fireEvent.click(yes);
    server.answers[GET] = listed('SUSPENDED');
    await act(async () => reply.settle(done));
    await screen.findByText('pharmacy company is suspended.');
    expect(server.to(SUSPEND)).toHaveLength(1);
    expect(server.to(SUSPEND)[0].headers.get('Idempotency-Key')).toMatch(/^[0-9a-f-]{36}$/);
    await waitFor(() => expect(actions()).toContain('Approve pharmacy company'));
});

test('nothing is offered on a list that is older than the last answer', async () => {
    const { server, user } = await open('REGULATOR', { [APPROVE]: refusal(409, 'INVALID_STATE'), [GET]: listed('SUSPENDED') });
    const read = later<Answer>();
    await user.click(action(/^Approve pharmacy/));
    server.answers[GET] = () => read.promise;
    await user.click(dialog().getByRole('button', { name: /^Approve/ }));
    await dialog().findByText(/not possible in the present state/);
    expect(actions()).toEqual([]);
    fireEvent.click(dialog().getByRole('button', { name: /^Approve/ }));
    expect(server.to(APPROVE)).toHaveLength(1);
    await act(async () => read.settle(listed('APPROVED')));
    // Someone else has approved it. The question is over, and the reason stays.
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(screen.getByText(/not possible in the present state/)).toBeDefined();
    expect(actions()).toContain('Suspend pharmacy company');
});

test('a change that waits for the ledger is shown as waiting in its row, until the ledger has it', async () => {
    const { server, user } = await open('REGULATOR', { [SUSPEND]: waiting });
    await user.click(action(/^Suspend pharmacy/));
    await user.click(dialog().getByRole('button', { name: /^Suspend/ }));
    await waitFor(() => expect(statusOf('pharmacy company').getByText('Waiting for ledger')).toBeDefined());
    expect(actions()).toEqual(['Suspend distributor company', 'Suspend manufacturer company']);
    server.answers[GET] = listed('SUSPENDED');
    await user.click(screen.getByRole('button', { name: 'Look again' }));
    await waitFor(() => expect(statusOf('pharmacy company').getByText('Suspended')).toBeDefined());
    expect(screen.queryByText('Waiting for ledger')).toBeNull();
});

test('while an outcome is unknown no other organisation can be changed, and asking again is about the same one', async () => {
    const { server, user } = await open('REGULATOR', { [SUSPEND]: noConnection });
    await user.click(action(/^Suspend pharmacy/));
    await user.click(dialog().getByRole('button', { name: /^Suspend/ }));
    await dialog().findByText('Outcome not known');
    await user.click(dialog().getByRole('button', { name: 'Close' }));
    expect(actions()).toEqual([]);
    fireEvent.click(action(/^Suspend manufacturer/));
    expect(screen.queryByRole('dialog')).toBeNull();
    server.answers[SUSPEND] = done;
    await user.click(screen.getByRole('button', { name: 'Ask again' }));
    await screen.findByText('pharmacy company is suspended.');
    const keys = server.to(SUSPEND).map(({ headers }) => headers.get('Idempotency-Key'));
    expect(keys[1]).toBe(keys[0]);
});
