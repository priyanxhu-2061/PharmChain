import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import { App } from '../../App';
import { createQueryClient } from '../../api/queryClient';
import { batch, medicine } from '../../test/catalogue';
import { type Answer, fakeApi, later, noConnection, person, refusal } from '../../test/fakeApi';

async function open(answers: Parameters<typeof fakeApi>[0] = {}, role = 'MANUFACTURER', url = '/batches') {
    window.history.replaceState(null, '', url);
    const server = fakeApi({
        'GET /auth/me': person(role), 'GET /batches': { status: 200, json: [batch()] },
        'GET /medicines': { status: 200, json: [medicine()] }, ...answers,
    });
    render(<App client={createQueryClient()}/>);
    await screen.findByRole('heading', { name: 'Batches' });
    return { server, user: userEvent.setup() };
}
type User = ReturnType<typeof userEvent.setup>;

async function fill(user: User, made: string, expires: string) {
    await user.click(screen.getByRole('button', { name: 'Register batch' }));
    await user.selectOptions(await screen.findByLabelText('Medicine'), 'medicine-1');
    await user.type(screen.getByLabelText('Batch number'), 'B-1');
    fireEvent.change(screen.getByLabelText('Manufacture date'), { target: { value: made } });
    fireEvent.change(screen.getByLabelText('Expiry date'), { target: { value: expires } });
    await user.click(screen.getByRole('button', { name: 'Register' }));
}

test('the state of each batch is shown in words, a recall before everything else', async () => {
    const states = [{}, { pending: true }, { recallStatus: 'REQUESTED' }, { recallStatus: 'RECALLED', pending: true }];
    await open({ 'GET /batches': { status: 200, json: states.map((state, at) => batch({ id: `${at}`, batchNo: `B-${at}`, ...state })) } });
    await screen.findByRole('link', { name: 'B-0' });
    expect(screen.getAllByRole('row').slice(1).map(row => within(row).getAllByRole('cell')[1].textContent))
        .toEqual(['Registered', 'Waiting for ledger', 'Recall requested', 'Recalled']);
    expect(screen.getByRole('link', { name: 'B-3' }).getAttribute('href')).toBe('/batches/3');
});

test('the search is sent when asked for, and left out when it is empty', async () => {
    const { server, user } = await open({}, 'REGULATOR');
    expect(server.to('GET /batches')[0].path).not.toContain('batchNo');
    expect(screen.queryByRole('button', { name: 'Register batch' })).toBeNull();
    await user.type(screen.getByLabelText('Batch number, or a part of it'), 'EX 1{Enter}');
    await waitFor(() => expect(server.to('GET /batches').at(-1)!.path).toContain('batchNo=EX+1'));
    await user.clear(screen.getByLabelText('Batch number, or a part of it'));
    await user.click(screen.getByRole('button', { name: 'Search' }));
    await waitFor(() => expect(window.location.search).toBe(''));
});

test.each(['2026-01-01', '2025-12-31'])('an expiry date of %s for a batch made on 2026-01-01 is stopped before sending', async expires => {
    const { server, user } = await open();
    await fill(user, '2026-01-01', expires);
    expect(screen.getByText('The expiry date must be after the manufacture date.')).toBeDefined();
    expect(document.activeElement).toBe(screen.getByLabelText('Expiry date'));
    expect(server.to('POST /batches')).toHaveLength(0);
});

test('a batch is sent with its dates as written and a key, and 202 is neither done nor failed', async () => {
    const { server, user } = await open({ 'POST /batches': { status: 202, json: batch({ status: 'PENDING', pending: true }) } });
    await fill(user, '2026-01-01', '2028-01-01');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(screen.getByRole('status').textContent).toContain('Waiting for ledger');
    const [sent] = server.to('POST /batches');
    expect(sent.body).toEqual({ medicineId: 'medicine-1', batchNo: 'B-1', manufactureDate: '2026-01-01', expiryDate: '2028-01-01' });
    expect(sent.headers.get('Idempotency-Key')).toMatch(/^[0-9a-f-]{36}$/);
});

test('while the outcome is unknown there is no form, so that "Ask again" cannot differ from what is on screen', async () => {
    const { server, user } = await open({ 'POST /batches': noConnection });
    await fill(user, '2026-01-01', '2028-01-01');
    await screen.findByText('Outcome not known');
    expect(screen.queryByLabelText('Expiry date')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Register' })).toBeNull();
    // Closed and opened again it is the same.
    await user.click(screen.getByRole('button', { name: 'Close' }));
    expect(screen.getByRole('button', { name: 'Ask again' })).toBeDefined();
    await user.click(screen.getByRole('button', { name: 'Register batch' }));
    expect(screen.queryByLabelText('Expiry date')).toBeNull();
    server.answers['POST /batches'] = { status: 201, json: batch() };
    await user.click(screen.getByRole('button', { name: 'Ask again' }));
    await screen.findByText('The batch is registered.');
    const [first, second] = server.to('POST /batches');
    expect(second.body).toEqual(first.body);
    expect(second.headers.get('Idempotency-Key')).toBe(first.headers.get('Idempotency-Key'));
});

test('after a refusal the focus is on the button that sends again, and in the window while it is being sent', async () => {
    const answer = later<Answer>();
    const { user } = await open({ 'POST /batches': () => answer.promise });
    await user.click(screen.getByRole('button', { name: 'Register batch' }));
    await user.selectOptions(await screen.findByLabelText('Medicine'), 'medicine-1');
    fireEvent.change(screen.getByLabelText('Manufacture date'), { target: { value: '2026-01-01' } });
    fireEvent.change(screen.getByLabelText('Expiry date'), { target: { value: '2028-01-01' } });
    await user.type(screen.getByLabelText('Batch number'), 'B-1{Enter}');
    // A disabled field cannot keep it: a browser would give it to the page behind.
    expect(document.activeElement!.matches('dialog *:not(:disabled)')).toBe(true);
    await act(async () => answer.settle(refusal(409, 'ALREADY_USED')));
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Register' }));
});

test('nothing can be typed while a batch is being sent', async () => {
    const answer = later<{ status: number; json: unknown }>();
    const { user } = await open({ 'POST /batches': () => answer.promise });
    await fill(user, '2026-01-01', '2028-01-01');
    expect(screen.getByLabelText('Batch number').matches(':disabled')).toBe(true);
    await act(async () => answer.settle(refusal(400, 'INVALID_INPUT') as { status: number; json: unknown }));
    expect(screen.getByLabelText('Batch number').matches(':disabled')).toBe(false);
});

test('an outcome for the operator can be closed, stays on the page until it is noted, and then the form is empty', async () => {
    const { user } = await open({ 'POST /batches': refusal(409, 'NOT_ON_LEDGER') });
    await fill(user, '2026-01-01', '2028-01-01');
    await screen.findByText(/tell the operator/);
    await user.click(screen.getByRole('button', { name: 'Close' }));
    expect(screen.getByText(/tell the operator/)).toBeDefined();
    await user.click(screen.getByRole('link', { name: 'Stock' }));
    expect(screen.getByRole('dialog', { name: 'Leave this page?' }).textContent).toMatch(/operator/);
    await user.click(screen.getByRole('button', { name: 'Stay on this page' }));
    await user.click(screen.getByRole('button', { name: 'I have noted this' }));
    expect(screen.queryByText(/tell the operator/)).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Register batch' }));
    expect(await screen.findByLabelText('Batch number')).toHaveProperty('value', '');
});

test('a taken batch number is a plain refusal in the window', async () => {
    const { user } = await open({ 'POST /batches': refusal(409, 'ALREADY_USED') });
    await fill(user, '2026-01-01', '2028-01-01');
    await within(screen.getByRole('dialog')).findByText('Not done');
});

test('the choice holds every own medicine, also those beyond the first hundred, and no others', async () => {
    const all = Array.from({ length: 230 }, (_, at) =>
        medicine({ id: `m-${at}`, code: `C-${at}`, manufacturerMsp: at % 2 ? 'MANUFACTURERMSP' : 'OtherMSP' }));
    const { server, user } = await open({
        'GET /medicines': ({ path }) => {
            const query = new URLSearchParams(path.split('?')[1]);
            const from = Number(query.get('offset'));
            return { status: 200, json: all.slice(from, from + Number(query.get('limit'))) };
        },
    });
    await user.click(screen.getByRole('button', { name: 'Register batch' }));
    const options = within(await screen.findByLabelText('Medicine')).getAllByRole('option').map(option => option.getAttribute('value'));
    expect(options).toEqual(['', ...all.filter((_, at) => at % 2).map(({ id }) => id)]);
    expect(server.to('GET /medicines')).toHaveLength(3);
});

test('without a medicine of its own a manufacturer is led to add one', async () => {
    const { user } = await open({ 'GET /medicines': { status: 200, json: [medicine({ manufacturerMsp: 'OtherMSP' })] } });
    await user.click(screen.getByRole('button', { name: 'Register batch' }));
    await user.click(await screen.findByRole('link', { name: 'Add one first.' }));
    await screen.findByRole('heading', { name: 'Medicines' });
});

test.each(['MANUFACTURER', 'REGULATOR'])('the page of a batch leads the %s to its packs in the stock', async role => {
    window.history.replaceState(null, '', '/batches/batch-1');
    fakeApi({ 'GET /auth/me': person(role), 'GET /batches/batch-1': { status: 200, json: batch() }, 'GET /medicines': { status: 200, json: [medicine()] } });
    render(<App client={createQueryClient()}/>);
    expect((await screen.findByRole('link', { name: 'Show the packs of this batch in the stock' })).getAttribute('href')).toBe('/stock?batch_id=batch-1');
});
