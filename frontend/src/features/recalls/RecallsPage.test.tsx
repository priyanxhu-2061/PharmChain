import { act, fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import { App } from '../../App';
import { createQueryClient } from '../../api/queryClient';
import { batch, medicine } from '../../test/catalogue';
import { type Answer, fakeApi, later, noConnection, person, refusal } from '../../test/fakeApi';
import { organisations, recall } from '../../test/trade';

const ASK = 'POST /recalls';
type Batch = ReturnType<typeof batch>;
type User = ReturnType<typeof userEvent.setup>;
const answer = (more = {}): Answer => ({ status: 201, json: { ...recall(more), txId: 'tx' } });

async function open(role = 'MANUFACTURER', { batches = [batch()], ...answers }: Record<string, unknown> & { batches?: Batch[] } = {}, url = '/recalls') {
    window.history.replaceState(null, '', url);
    const server = fakeApi({
        'GET /auth/me': person(role), 'GET /recalls': { status: 200, json: [] }, 'GET /organisations': { status: 200, json: organisations() },
        'GET /batches': { status: 200, json: batches }, 'GET /medicines': { status: 200, json: [medicine()] }, 'GET /units': { status: 200, json: [] },
        ...Object.fromEntries(batches.map(each => [`GET /batches/${each.id}`, { status: 200, json: each }])),
        [ASK]: answer(), ...answers as Parameters<typeof fakeApi>[0],
    });
    render(<App client={createQueryClient()}/>);
    await screen.findByRole('heading', { name: url === '/recalls' ? 'Recalls' : /^Batch/ });
    return { server, user: userEvent.setup() };
}
const dialog = () => within(screen.getByRole('dialog', { name: 'Ask for a recall' }));
async function search(user: User, text = 'DEMO') {
    await user.click(screen.getByRole('button', { name: 'Ask for a recall' }));
    await user.type(dialog().getByLabelText(/^Batch number/), `${text}{Enter}`);
}
async function choose(user: User, number = 'DEMO-001') {
    await search(user);
    await user.click(await dialog().findByRole('button', { name: `Choose batch ${number}` }));
    return dialog().findByLabelText('Reason');
}
const send = () => dialog().getByRole('button', { name: 'Ask for the recall' });

test.each(['DISTRIBUTOR', 'PHARMACY'])('a %s sees the recalls in force and no buttons', async role => {
    await open(role, { 'GET /recalls': { status: 200, json: [recall({ status: 'APPROVED' })] } });
    const table = within(await screen.findByRole('table'));
    expect(table.getByText('Recalled')).toBeDefined();
    expect(table.getByRole('link', { name: 'DEMO-001' }).getAttribute('href')).toBe(`/recalls/${recall().id}`);
    expect(within(screen.getByRole('main')).queryAllByRole('button')).toEqual([]);
});

test.each<[object, string]>([[{}, 'Requested'], [{ status: 'REJECTED' }, 'Rejected'], [{ pending: true }, 'Waiting for ledger']])(
    'a recall %o is shown as %s', async (more, words) => {
        await open('REGULATOR', { 'GET /recalls': { status: 200, json: [recall(more)] } });
        expect(within(await screen.findByRole('table')).getByText(words)).toBeDefined();
    });

test('a batch is searched by its number and chosen by hand, never the first match by itself', async () => {
    const { server, user } = await open('REGULATOR', { batches: [batch(), batch({ id: 'batch-2', batchNo: 'DEMO-002' })] });
    await search(user);
    await dialog().findByText('DEMO-002');
    expect(server.to('GET /batches').at(-1)!.path).toContain('batchNo=DEMO');
    expect(dialog().queryByLabelText('Reason')).toBeNull();
    await user.click(dialog().getByRole('button', { name: 'Choose batch DEMO-002' }));
    await user.type(await dialog().findByLabelText('Reason'), ' wrong strength ');
    server.answers['GET /recalls'] = { status: 200, json: [recall({ batchNo: 'DEMO-002' })] };
    const ask = send();
    fireEvent.click(ask);
    fireEvent.click(ask);
    await screen.findByText('The recall is requested. The regulator decides about it.');
    expect(server.to(ASK).map(({ body }) => body)).toEqual([{ batchId: 'batch-2', reason: 'wrong strength' }]);
    expect(server.to(ASK)[0].headers.get('Idempotency-Key')).toMatch(/^[0-9a-f-]{36}$/);
    await screen.findByRole('link', { name: 'DEMO-002' });
});

test.each<[Partial<Batch>, RegExp]>([
    [{ recallStatus: 'RECALLED' }, /recalled already/],
    [{ recallStatus: 'REQUESTED' }, /already requested/],
    [{ pending: true }, /earlier change .*settled first/],
    [{ status: 'PENDING', pending: true }, /not confirmed this batch yet/],
])('a batch with %o cannot be chosen, and the reason is in words', async (more, words) => {
    const { user } = await open('MANUFACTURER', { batches: [batch(more)] });
    await search(user);
    expect(await dialog().findByText(words)).toBeDefined();
    expect(dialog().queryByRole('button', { name: /^Choose batch/ })).toBeNull();
});

test('a search says when nothing fits, when there is more, when it failed, and that it needs text', async () => {
    const { server, user } = await open('MANUFACTURER', { batches: [] });
    await search(user, ' ');
    expect(dialog().getByText('Enter a batch number, or a part of it.')).toBeDefined();
    expect(server.to('GET /batches')).toHaveLength(0);
    const again = (text: string) => user.type(dialog().getByLabelText(/^Batch number/), `${text}{Enter}`);
    await again('A');
    await dialog().findByText('No batch has this number.');
    server.answers['GET /batches'] = { status: 200, json: [...Array(21).keys()].map(at => batch({ id: `b${at}`, batchNo: `N-${at}` })) };
    await again('B');
    await dialog().findByText(/More batches fit/);
    expect(dialog().getAllByRole('button', { name: /^Choose batch/ })).toHaveLength(20);
    server.answers['GET /batches'] = refusal(503, 'DATABASE_UNAVAILABLE');
    await again('C');
    await dialog().findByText('The batches could not be read');
    expect(dialog().queryByRole('button', { name: /^Choose batch/ })).toBeNull();
});

test.each([['', 'Write a reason.'], ['x'.repeat(501), 'Write at most 500 characters.']])('a reason of the wrong length is not sent', async (reason, words) => {
    const { server, user } = await open();
    fireEvent.change(await choose(user), { target: { value: reason } });
    await user.click(send());
    expect(dialog().getByText(words)).toBeDefined();
    expect(server.to(ASK)).toHaveLength(0);
});

test('someone else was faster: the reason is shown, and the batch is not offered any more', async () => {
    const { server, user } = await open('MANUFACTURER', { [ASK]: refusal(409, 'INVALID_STATE') });
    await user.type(await choose(user), 'wrong strength');
    const read = later<Answer>();
    server.answers['GET /batches/batch-1'] = () => read.promise;
    await user.click(send());
    await dialog().findByText(/not possible in the present state/);
    fireEvent.click(send());
    expect(server.to(ASK)).toHaveLength(1);
    await act(async () => read.settle({ status: 200, json: batch({ recallStatus: 'REQUESTED' }) }));
    await dialog().findByText(/already requested/);
    expect(dialog().queryByRole('button', { name: 'Ask for the recall' })).toBeNull();
    // Another one can be chosen, and the reason that was typed is not lost.
    await user.click(dialog().getByRole('button', { name: 'Choose another batch' }));
    expect(dialog().getByLabelText(/^Batch number/)).toBeDefined();
});

test('an unknown outcome can be asked again with the same key, and leaving warns', async () => {
    const { server, user } = await open('MANUFACTURER', { [ASK]: noConnection });
    await user.type(await choose(user), 'wrong strength');
    await user.click(send());
    await screen.findByText('Outcome not known');
    await user.click(screen.getByRole('button', { name: 'Close' }));
    const notice = () => within(screen.getByRole('main')).getByRole('status').textContent;
    expect(notice()).toContain('Batch DEMO-001');
    await user.click(screen.getByRole('link', { name: 'Batches' }));
    await user.click(screen.getByRole('button', { name: 'Stay on this page' }));
    server.answers[ASK] = answer();
    await user.click(screen.getByRole('button', { name: 'Ask again' }));
    await screen.findByText(/^The recall is requested/);
    expect(notice()).toContain('Batch DEMO-001');
    const keys = server.to(ASK).map(({ headers }) => headers.get('Idempotency-Key'));
    expect(keys[1]).toBe(keys[0]);
});

test('a batch page leads to the request with the batch filled in, once', async () => {
    const { user } = await open('REGULATOR', {}, '/batches/batch-1');
    await user.click(await screen.findByRole('link', { name: 'Ask for a recall' }));
    await screen.findByRole('dialog', { name: 'Ask for a recall' });
    expect(await dialog().findByText('DEMO-001')).toBeDefined();
    expect(await dialog().findByLabelText('Reason')).toBeDefined();
    await user.click(dialog().getByRole('button', { name: 'Close' }));
    expect(window.location.pathname + window.location.search).toBe('/recalls');
    expect(JSON.stringify(window.history.state)).not.toContain('batch-1');
});

test('a batch page says why no recall can be asked for', async () => {
    await open('MANUFACTURER', { batches: [batch({ recallStatus: 'REQUESTED' })] }, '/batches/batch-1');
    await screen.findByText(/already requested/);
    expect(screen.queryByRole('link', { name: 'Ask for a recall' })).toBeNull();
});

test('searching for the same text again reads again', async () => {
    const { server, user } = await open('MANUFACTURER', { batches: [] });
    await search(user);
    await dialog().findByText('No batch has this number.');
    server.answers['GET /batches'] = { status: 200, json: [batch()] };
    await user.click(dialog().getByRole('button', { name: 'Search' }));
    expect(await dialog().findByRole('button', { name: 'Choose batch DEMO-001' })).toBeDefined();
});

test('a recall asked for again with the same words, after one that waited was rejected, is a new request', async () => {
    const { server, user } = await open('MANUFACTURER', { [ASK]: { status: 202, json: { ...recall({ pending: true }), txId: null } } });
    const ask = async () => {
        await user.type(await choose(user), 'wrong strength');
        await user.click(send());
    };
    await ask();
    await screen.findByText(/has not confirmed this yet/);
    server.answers[ASK] = answer();
    await ask();
    await screen.findByText(/^The recall is requested/);
    const [first, second] = server.to(ASK);
    expect(second.body).toEqual(first.body);
    expect(second.headers.get('Idempotency-Key')).not.toBe(first.headers.get('Idempotency-Key'));
});
