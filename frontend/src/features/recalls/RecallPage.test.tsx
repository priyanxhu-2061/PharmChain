import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import { App } from '../../App';
import { createQueryClient } from '../../api/queryClient';
import { type Answer, fakeApi, later, noConnection, person, refusal } from '../../test/fakeApi';
import { organisations, recall } from '../../test/trade';

const ID = recall().id;
const GET = `GET /recalls/${ID}`;
const APPROVE = `POST /recalls/${ID}/approve`;
const REJECT = `POST /recalls/${ID}/reject`;
const answer = (more: Parameters<typeof recall>[0] = {}): Answer => ({ status: 200, json: recall(more) });
type User = ReturnType<typeof userEvent.setup>;

async function open(role = 'REGULATOR', answers: Parameters<typeof fakeApi>[0] = {}) {
    window.history.replaceState(null, '', `/recalls/${ID}`);
    const server = fakeApi({
        'GET /auth/me': person(role), [GET]: answer(), 'GET /organisations': { status: 200, json: organisations() },
        'GET /recalls': { status: 200, json: [] }, ...answers,
    });
    render(<App client={createQueryClient()}/>);
    await screen.findByText('Reason of the request');
    return { server, user: userEvent.setup() };
}
const button = (name: string) => screen.queryByRole('button', { name });
const offered = () => ['Approve recall', 'Reject'].filter(button);
const dialog = () => within(screen.getByRole('dialog'));
async function approve(user: User, number = 'DEMO-001') {
    await user.click(button('Approve recall')!);
    await user.type(dialog().getByLabelText(/^Batch number/), number);
    await user.click(dialog().getByRole('button', { name: 'Approve recall' }));
}

test.each<[string, Parameters<typeof recall>[0], string[]]>([
    ['REGULATOR', {}, ['Approve recall', 'Reject']],
    ['MANUFACTURER', {}, []],
    ['REGULATOR', { pending: true }, []],
    ['REGULATOR', { status: 'APPROVED' }, []],
    ['REGULATOR', { status: 'REJECTED' }, []],
    ['PHARMACY', { status: 'APPROVED' }, []],
    ['DISTRIBUTOR', { status: 'APPROVED' }, []],
])('a %s with a recall %o is offered %o', async (role, more, actions) => {
    await open(role, { [GET]: answer(more) });
    expect(offered()).toEqual(actions);
});

test('the page shows who asked, both reasons, and the way to the packs', async () => {
    await open('MANUFACTURER', { [GET]: answer({ status: 'REJECTED', decisionReason: 'the print is right', decidedAt: '2026-12-24T09:00:00Z' }) });
    await screen.findByText('manufacturer company');
    for (const text of ['wrong strength printed', 'the print is right', 'Rejected', 'Demo Paracetamol']) {
        expect(screen.getByText(text)).toBeDefined();
    }
    expect(screen.getByRole('link', { name: /packs of this batch/ }).getAttribute('href')).toBe('/stock?batch_id=batch-1');
});

test('approving says what follows, and needs the batch number typed exactly', async () => {
    const { server, user } = await open('REGULATOR', { [APPROVE]: answer({ status: 'APPROVED' }) });
    await user.click(button('Approve recall')!);
    expect(screen.getByRole('dialog').textContent).toMatch(/cannot be shipped, accepted or sold any more.*cannot be undone/);
    const field = dialog().getByLabelText(/^Batch number/);
    const yes = dialog().getByRole('button', { name: 'Approve recall' });
    for (const wrong of ['', 'demo-001', 'DEMO-00', 'DEMO-0011']) {
        fireEvent.change(field, { target: { value: wrong } });
        await user.click(yes);
        expect(dialog().getByText('This is not the number of the batch. Type it exactly as above.')).toBeDefined();
    }
    expect(server.to(APPROVE)).toHaveLength(0);
    fireEvent.change(field, { target: { value: 'DEMO-001' } });
    server.answers[GET] = answer({ status: 'APPROVED' });
    fireEvent.click(yes);
    fireEvent.click(yes);
    await screen.findByText('The recall is approved.');
    expect(server.to(APPROVE)).toHaveLength(1);
    expect(server.to(APPROVE)[0].headers.get('Idempotency-Key')).toMatch(/^[0-9a-f-]{36}$/);
    await screen.findByText('Recalled');
    expect(offered()).toEqual([]);
    expect(document.activeElement!.textContent).toContain('Recall of batch DEMO-001');
});

test('rejecting needs a reason and sends it', async () => {
    const { server, user } = await open('REGULATOR', { [REJECT]: answer({ status: 'REJECTED' }) });
    await user.click(button('Reject')!);
    await user.click(dialog().getByRole('button', { name: 'Reject recall' }));
    expect(dialog().getByText('Write a reason.')).toBeDefined();
    await user.type(dialog().getByLabelText('Reason'), ' the print is right ');
    server.answers[GET] = answer({ status: 'REJECTED' });
    await user.click(dialog().getByRole('button', { name: 'Reject recall' }));
    await screen.findByText('The recall is rejected.');
    expect(server.to(REJECT).map(({ body }) => body)).toEqual([{ reason: 'the print is right' }]);
});

test('another regulator was faster: the reason stays, and nothing is offered on old data', async () => {
    const read = later<Answer>();
    const { server, user } = await open('REGULATOR', { [APPROVE]: refusal(409, 'INVALID_STATE') });
    server.answers[GET] = () => read.promise;
    await approve(user);
    await screen.findByText(/not possible in the present state/);
    expect(offered()).not.toContain('Reject');
    await act(async () => read.settle(answer({ status: 'REJECTED' })));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(screen.getByText(/not possible in the present state/)).toBeDefined();
    expect(offered()).toEqual([]);
});

test('while nobody knows whether it was approved it cannot be rejected', async () => {
    const { server, user } = await open('REGULATOR', { [APPROVE]: noConnection });
    await approve(user);
    await dialog().findByText('Outcome not known');
    await user.click(dialog().getByRole('button', { name: 'Close' }));
    expect(button('Reject')).toBeNull();
    server.answers[APPROVE] = answer({ status: 'APPROVED' });
    server.answers[GET] = answer({ status: 'APPROVED' });
    await user.click(button('Ask again')!);
    await screen.findByText('The recall is approved.');
    const keys = server.to(APPROVE).map(({ headers }) => headers.get('Idempotency-Key'));
    expect(keys[1]).toBe(keys[0]);
});

test('a decision that waits for the ledger shows one notice and offers nothing', async () => {
    const { server, user } = await open('REGULATOR', { [APPROVE]: { status: 202, json: recall({ pending: true }) } });
    server.answers[GET] = answer({ pending: true });
    await approve(user);
    await screen.findByRole('button', { name: 'Look again' });
    expect(screen.getAllByText('Waiting for ledger', { selector: 'p' })).toHaveLength(1);
    expect(offered()).toEqual([]);
    server.answers[GET] = answer();
    await user.click(button('Look again')!);
    await waitFor(() => expect(offered()).toEqual(['Approve recall', 'Reject']));
});

test('a recall that this role may not see shows the answer of the API and the way back', async () => {
    window.history.replaceState(null, '', `/recalls/${ID}`);
    fakeApi({ 'GET /auth/me': person('PHARMACY'), [GET]: refusal(404, 'NOT_FOUND'), 'GET /organisations': { status: 200, json: [] } });
    render(<App client={createQueryClient()}/>);
    await screen.findByText(/not found, or your organisation may not see it/);
    expect(screen.getByRole('link', { name: 'All recalls' }).getAttribute('href')).toBe('/recalls');
});

test('the typed number is gone once the window was closed', async () => {
    const { user } = await open();
    await user.click(button('Approve recall')!);
    await user.type(dialog().getByLabelText(/^Batch number/), 'DEMO-001');
    await user.click(dialog().getByRole('button', { name: 'Close' }));
    await user.click(button('Approve recall')!);
    expect(dialog().getByLabelText<HTMLInputElement>(/^Batch number/).value).toBe('');
});

test.each<[string, string, string, number]>([
    ['another form of the same letters', 'CAF\u00c9-1', 'CAFE\u0301-1', 1],
    ['a no-break space in the number', 'LOT\u00a07', 'LOT 7', 1],
    ['a no-break space that was typed', 'LOT 7', 'LOT\u202f7', 1],
    ['another case', 'LOT 7', 'lot 7', 0],
    ['no space', 'LOT 7', 'LOT7', 0],
    ['letters that only look alike', 'LOT \u2460', 'LOT 1', 0],
])('the typed number may differ only in what nobody can see: %s', async (_, batchNo, typed, sent) => {
    const { server, user } = await open('REGULATOR', { [GET]: answer({ batchNo }), [APPROVE]: answer({ batchNo, status: 'APPROVED' }) });
    await user.click(button('Approve recall')!);
    fireEvent.change(dialog().getByLabelText(/^Batch number/), { target: { value: typed } });
    await user.click(dialog().getByRole('button', { name: 'Approve recall' }));
    await waitFor(() => expect(server.to(APPROVE)).toHaveLength(sent));
});

test('opening the page does not take the focus', async () => {
    await open();
    expect(offered()).toHaveLength(2);
    expect(document.activeElement).toBe(document.body);
});
