import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import { App } from '../../App';
import { createQueryClient } from '../../api/queryClient';
import { type Answer, fakeApi, later, noConnection, person, refusal, signedOut } from '../../test/fakeApi';
import { code, organisations, pack, sale } from '../../test/trade';

const SELL = 'POST /sales';
type Pack = ReturnType<typeof pack>;
type User = ReturnType<typeof userEvent.setup>;
const mine = (number: number, more: Partial<Pack> = {}) => pack(number, { ownerMsp: 'PHARMACYMSP', status: 'AT_PHARMACY', ...more });
const stockOf = (packs: Pack[]) => ({ path }: { path: string }): Answer => {
    const wanted = new URLSearchParams(path.split('?')[1]).get('unit_code');
    return { status: 200, json: packs.filter(({ unitCode }) => !wanted || unitCode === wanted) };
};
const sold = (number: number): Answer => ({ status: 201, json: { unitCode: code(number), pending: false, txId: 'tx' } });
const waiting = (number: number): Answer => ({ status: 202, json: { unitCode: code(number), pending: true, txId: null } });

async function open(packs: Pack[], answers: Parameters<typeof fakeApi>[0] = {}, url = '/sales') {
    window.history.replaceState(null, '', url);
    const server = fakeApi({
        'GET /auth/me': person('PHARMACY'), 'GET /units': stockOf(packs), 'GET /sales': { status: 200, json: [] }, 'GET /shipments': { status: 200, json: [] },
        'GET /organisations': { status: 200, json: organisations() }, [SELL]: sold(1), ...answers,
    });
    render(<App client={createQueryClient()}/>);
    await screen.findByRole('heading', { name: url === '/sales' ? 'Sales' : 'Stock' });
    return { server, user: userEvent.setup() };
}
const field = () => screen.queryByLabelText<HTMLInputElement>(/^Pack code/);
// As a hand scanner does: the text, then Enter.
const scan = (user: User, text: string) => user.type(field()!, `${text}{Enter}`);
const sell = () => screen.queryByRole('button', { name: 'Sell this pack' });
const question = () => screen.findByRole('region', { name: 'Pack to sell' });

test('the field is ready for a scanner, and a pack is asked for by its code alone', async () => {
    const { server, user } = await open([mine(1)]);
    expect(document.activeElement).toBe(field());
    const payload = btoa(JSON.stringify({ u: code(1) })).replace(/=+$/, '');
    await scan(user, `https://localhost:5173/verify#${payload}.a-signature`);
    const asked = within(await question());
    for (const text of [code(1), 'Demo Paracetamol', 'DEMO-001', '2099-01-01']) {
        expect(await asked.findByText(text)).toBeDefined();
    }
    const [{ path }] = server.to('GET /units');
    expect(new URLSearchParams(path.split('?')[1]).get('unit_code')).toBe(code(1));
    // Nothing is sold before the question is answered, and the signature is nowhere.
    expect(server.to(SELL)).toHaveLength(0);
    expect(document.documentElement.innerHTML + window.location.href + JSON.stringify(window.history.state)).not.toContain('a-signature');
    expect(window.location.href).not.toContain(code(1));
});

test('another Enter of the scanner does not sell', async () => {
    const { server, user } = await open([mine(1)]);
    await scan(user, code(1));
    await waitFor(() => expect(sell()).not.toBeNull());
    await user.keyboard(`${code(2)}{Enter}`);
    expect(server.to(SELL)).toHaveLength(0);
    expect(sell()).not.toBeNull();
});

test('a double click on Sell sends one request; then the field is empty and focused, and the list is fresh', async () => {
    const reply = later<Answer>();
    const { server, user } = await open([mine(1)], { [SELL]: () => reply.promise });
    await screen.findByText('No sales yet.');
    await scan(user, code(1));
    const button = await screen.findByRole('button', { name: 'Sell this pack' });
    fireEvent.click(button);
    fireEvent.click(button);
    server.answers['GET /sales'] = { status: 200, json: [sale(1)] };
    await act(async () => reply.settle(sold(1)));
    expect(server.to(SELL).map(({ body }) => body)).toEqual([{ unitCode: code(1) }]);
    expect(server.to(SELL)[0].headers.get('Idempotency-Key')).toMatch(/^[0-9a-f-]{36}$/);
    const result = (await screen.findByText('The pack is sold.')).closest('[role=status]')!;
    expect(result.textContent).toContain(code(1));
    expect(field()!.value).toBe('');
    expect(document.activeElement).toBe(field());
    expect(within(await screen.findByRole('table', { name: 'Sales' })).getByRole('link', { name: code(1) })).toBeDefined();
});

test.each<[string, Pack[], RegExp]>([
    ['is not there', [], /not in the stock of your organisation/],
    ['is sold', [mine(1, { status: 'SOLD' })], /already been sold/],
    ['is redeemed', [mine(1, { status: 'REDEEMED' })], /already been sold/],
    ['is recalled', [mine(1, { recalled: true })], /batch is recalled/],
    ['is expired', [mine(1, { expiryDate: '2020-01-01' })], /expiry date has passed/],
    ['has an open change', [mine(1, { pending: true })], /earlier change .* waiting for the ledger/i],
    ['has another state', [mine(1, { status: 'IN_TRANSIT' })], /Only packs with the state "At pharmacy"/],
])('a pack that %s cannot be sold, and the page says why', async (_, packs, words) => {
    const { user } = await open(packs);
    await scan(user, code(1));
    expect(await within(await question()).findByText(words)).toBeDefined();
    expect(sell()).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Another pack' }));
    expect(document.activeElement).toBe(field());
});

test.each<[string, number, Partial<Pack>, RegExp]>([
    ['ALREADY_SOLD', 409, { status: 'SOLD' }, /already been sold/],
    ['RECALLED', 409, { recalled: true }, /batch is recalled/],
    ['CONFLICT', 409, {}, /changed at the same time/],
])('the contract refuses with %s: the reason stays, and the pack is shown as it is now', async (reason, status, now, words) => {
    const { server, user } = await open([mine(1)], { [SELL]: refusal(status, reason) });
    await scan(user, code(1));
    await screen.findByRole('button', { name: 'Sell this pack' });
    const read = later<Answer>();
    server.answers['GET /units'] = () => read.promise;
    await user.click(sell()!);
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toMatch(words);
    // The pack on screen is older than the answer.
    expect(sell()).toBeNull();
    await act(async () => read.settle(stockOf([mine(1, now)])({ path: '' })));
    await waitFor(() => expect(!!sell()).toBe(reason === 'CONFLICT'));
    expect(screen.getByRole('alert').textContent).toMatch(words);
});

test('an unknown outcome keeps the user on that pack, and asking again uses the same key', async () => {
    const { server, user } = await open([mine(1)], { [SELL]: noConnection });
    await scan(user, code(1));
    await user.click(await screen.findByRole('button', { name: 'Sell this pack' }));
    await screen.findByText('Outcome not known');
    expect((await question()).textContent).toContain(code(1));
    expect([field(), sell(), screen.queryByRole('button', { name: 'Another pack' })]).toEqual([null, null, null]);
    await user.click(screen.getByRole('link', { name: 'Stock' }));
    await user.click(within(screen.getByRole('dialog', { name: 'Leave this page?' })).getByRole('button', { name: 'Stay on this page' }));
    server.answers[SELL] = sold(1);
    await user.click(screen.getByRole('button', { name: 'Ask again' }));
    await screen.findByText('The pack is sold.');
    const keys = server.to(SELL).map(({ headers }) => headers.get('Idempotency-Key'));
    expect(keys[1]).toBe(keys[0]);
    expect(field()).not.toBeNull();
});

test('an outcome for the operator stays until it is noted', async () => {
    const { user } = await open([mine(1)], { [SELL]: refusal(409, 'NOT_ON_LEDGER') });
    await scan(user, code(1));
    await user.click(await screen.findByRole('button', { name: 'Sell this pack' }));
    await user.click(await screen.findByRole('button', { name: 'I have noted this' }));
    expect(field()!.value).toBe('');
});

test('a sale that waits for the ledger is neither sold nor refused, and the next pack can be scanned', async () => {
    const { server, user } = await open([mine(1), mine(2)], { [SELL]: waiting(1), 'GET /sales': { status: 200, json: [sale(1, { pending: true })] } });
    await scan(user, code(1));
    await user.click(await screen.findByRole('button', { name: 'Sell this pack' }));
    await screen.findByText(/ledger has not confirmed this yet/);
    expect(screen.queryByText('The pack is sold.')).toBeNull();
    expect(within(screen.getByRole('table')).getAllByText('Waiting for ledger').length).toBeGreaterThan(0);
    server.answers[SELL] = sold(2);
    await scan(user, code(2));
    // The answer about the pack before is gone. The sales below still show it.
    expect(screen.queryByText(/ledger has not confirmed this yet/)).toBeNull();
    await user.click(await screen.findByRole('button', { name: 'Sell this pack' }));
    expect((await screen.findByText('The pack is sold.')).closest('[role=status]')!.textContent).toContain(code(2));
});

test('what is no pack code is not asked for', async () => {
    const { server, user } = await open([]);
    await scan(user, 'hello');
    expect(screen.getByText(/neither a pack code/)).toBeDefined();
    expect(document.activeElement).toBe(field());
    expect(server.to('GET /units')).toHaveLength(0);
});

test('a pack that cannot be read is not called missing', async () => {
    const { server, user } = await open([mine(1)], { 'GET /units': refusal(503, 'DATABASE_UNAVAILABLE') });
    await scan(user, code(1));
    await screen.findByText('This pack could not be read');
    expect(screen.queryByText(/not in the stock/)).toBeNull();
    server.answers['GET /units'] = stockOf([mine(1)]);
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('button', { name: 'Sell this pack' })).toBeDefined();
});

test('the stock offers Sell for packs that can be sold; it fills the pack in, asks, and puts no code in the address', async () => {
    const packs = [mine(1), mine(2, { status: 'SOLD' }), mine(3, { recalled: true }), mine(4, { pending: true }), mine(5, { expiryDate: '2020-01-01' })];
    const { server, user } = await open(packs, {}, '/stock');
    await screen.findByRole('table');
    const links = screen.getAllByRole('link', { name: /^Sell pack/ });
    expect(links.map(link => link.getAttribute('aria-label'))).toEqual([`Sell pack ${code(1)}`]);
    await user.click(links[0]);
    expect((await question()).textContent).toContain(code(1));
    await screen.findByRole('button', { name: 'Sell this pack' });
    expect(window.location.pathname + window.location.search + window.location.hash).toBe('/sales');
    expect(server.to(SELL)).toHaveLength(0);
    // Used once: a reload or "back" must not bring the pack back after its sale.
    expect(JSON.stringify(window.history.state)).not.toContain(code(1));
});

test('the page claims nothing about the medicine and asks nothing about the buyer', async () => {
    const { user } = await open([mine(1)], { 'GET /sales': { status: 200, json: [sale(2)] } });
    await scan(user, code(1));
    await user.click(await screen.findByRole('button', { name: 'Sell this pack' }));
    await screen.findByText('The pack is sold.');
    expect(document.body.textContent).not.toMatch(/genuine|authentic|verified|real medicine/i);
    expect(screen.getAllByRole('textbox')).toHaveLength(1);
});

test.each<[string, Partial<Pack>, boolean]>([['can still be sold', {}, true], ['was sold meanwhile', { status: 'SOLD' }, false]])(
    'the session ended during the sale, and the pack %s: that alone decides whether it can be sent', async (_, now, possible) => {
        const { server, user } = await open([mine(1)], { [SELL]: signedOut });
        await scan(user, code(1));
        server.answers['GET /units'] = signedOut;
        await user.click(await screen.findByRole('button', { name: 'Sell this pack' }));
        const window = within(await screen.findByRole('dialog', { name: 'Your session has ended' }));
        server.answers['POST /auth/login'] = person('PHARMACY');
        server.answers['GET /units'] = stockOf([mine(1, now)]);
        server.answers[SELL] = sold(1);
        await user.type(window.getByLabelText('Password'), 'a-long-password-1');
        await user.click(window.getByRole('button', { name: 'Sign in' }));
        await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
        if (!possible) {
            await screen.findByText('This pack cannot be sold');
            expect(screen.queryByText('Not done')).toBeNull();
        }
        await waitFor(() => expect(!!sell()).toBe(possible));
        expect(screen.queryByRole('button', { name: 'Send again' })).toBeNull();
        if (possible) {
            await user.click(sell()!);
            await screen.findByText('The pack is sold.');
            const keys = server.to(SELL).map(({ headers }) => headers.get('Idempotency-Key'));
            expect(keys[1]).toBe(keys[0]);
        }
    });

test.each(['asked about', 'sent'])('a pack that is scanned while another is being %s gets an answer, and is kept nowhere', async when => {
    const { user } = await open([mine(1)], { [SELL]: () => later<Answer>().promise });
    await scan(user, code(1));
    await screen.findByRole('button', { name: 'Sell this pack' });
    // It was there before, empty, so that a screen reader notices the words.
    const hint = within(await question()).getByRole('status');
    expect(hint.textContent).toBe('');
    if (when === 'sent') {
        await user.click(sell()!);
    }
    await user.keyboard('{Tab}{Shift}');
    expect(hint.textContent).toBe('');
    fireEvent.keyDown(document.body, { key: code(2)[0] });
    expect(hint.textContent).toBe('Finish this pack first.');
    expect(document.documentElement.innerHTML).not.toContain(code(2));
});
