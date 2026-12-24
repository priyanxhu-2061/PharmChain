import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test, vi } from 'vitest';
import { App } from '../../App';
import type { Schemas } from '../../api/client';
import { createQueryClient } from '../../api/queryClient';
import { batch, group, labels, medicine } from '../../test/catalogue';
import { type Answer, fakeApi, later, noConnection, person, refusal, signedOut } from '../../test/fakeApi';

const UNITS = 'POST /batches/batch-1/units';
const SCRATCH = labels(1)[0].scratchCode;
type Server = ReturnType<typeof fakeApi>;

async function open(answers: Parameters<typeof fakeApi>[0] = {}, of: Partial<Schemas['BatchOut']> = {}, role = 'MANUFACTURER') {
    window.history.replaceState(null, '', '/batches/batch-1');
    const server = fakeApi({
        'GET /auth/me': person(role), 'GET /batches/batch-1': { status: 200, json: batch(of) }, 'GET /batches': { status: 200, json: [] },
        'GET /medicines': { status: 200, json: [medicine()] }, 'POST /auth/logout': { status: 204 },
        [UNITS]: { status: 201, json: group(2) }, ...answers,
    });
    const client = createQueryClient();
    render(<App client={client}/>);
    await screen.findByRole('heading', { name: 'Batch DEMO-001' });
    return { server, client, user: userEvent.setup() };
}
type User = ReturnType<typeof userEvent.setup>;

async function make(user: User, count: string) {
    await user.click(screen.getByRole('button', { name: 'Make packs' }));
    const dialog = within(screen.getByRole('dialog', { name: 'Make packs' }));
    await user.type(dialog.getByLabelText('Number of packs'), count);
    await user.click(dialog.getByRole('button', { name: 'Make packs' }));
}
async function sayPrinted(user: User) {
    await user.click(screen.getByRole('button', { name: 'I have printed them' }));
    await user.click(screen.getByRole('button', { name: 'Yes, all are printed' }));
}
const keys = (server: Server) => server.to(UNITS).map(({ headers }) => headers.get('Idempotency-Key'));
const warning = () => screen.queryByRole('dialog', { name: 'Leave this page?' });
// What a browser does before a page is closed or reloaded: true if it would ask.
const asksBeforeClosing = () => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }));

test('new packs show their labels once, and nothing is asked after they are printed', async () => {
    const print = vi.fn();
    vi.stubGlobal('print', print);
    const { server, user } = await open();
    expect(asksBeforeClosing()).toBe(false);
    await make(user, '2');
    await screen.findByRole('heading', { name: 'Labels for 2 new packs' });
    expect(server.to(UNITS)[0].body).toEqual({ count: 2 });
    expect(screen.getByText('These codes are shown once.')).toBeDefined();
    expect(screen.getByText(/A PDF of this sheet holds the secret codes too/)).toBeDefined();
    expect(screen.getAllByText(/^SCR/)).toHaveLength(2);
    await user.click(screen.getByRole('button', { name: 'Print sheet' }));
    expect(print).toHaveBeenCalledOnce();
    // Pressing "Print sheet" does not prove that anything was printed.
    expect(asksBeforeClosing()).toBe(true);

    await user.click(screen.getByRole('button', { name: 'I have printed them' }));
    // One wrong click must not cost the labels.
    const question = within(screen.getByRole('dialog', { name: 'Are all labels printed?' }));
    expect(question.getByText(/never shown again/)).toBeDefined();
    expect(document.activeElement).toBe(question.getByRole('button', { name: 'Not yet' }));
    await user.click(question.getByRole('button', { name: 'Not yet' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByText(SCRATCH)).toBeDefined();
    expect(asksBeforeClosing()).toBe(true);
    await sayPrinted(user);
    await screen.findByRole('heading', { name: 'Batch DEMO-001' });
    expect(document.body.innerHTML).not.toContain('SCR');
    expect(asksBeforeClosing()).toBe(false);
    await user.click(screen.getByRole('link', { name: 'Batches' }));
    await screen.findByRole('heading', { name: 'Batches' });
    expect(warning()).toBeNull();
});

test('leaving unprinted labels asks first; staying keeps them, leaving drops them', async () => {
    const { user } = await open();
    await make(user, '2');
    await screen.findByText(SCRATCH);
    await user.click(screen.getByRole('link', { name: 'Batches' }));
    expect(warning()!.textContent).toMatch(/labels are not marked as printed.*lost/);
    await user.click(screen.getByRole('button', { name: 'Stay on this page' }));
    expect(warning()).toBeNull();
    expect(screen.getByText(SCRATCH)).toBeDefined();

    await user.click(screen.getByRole('link', { name: 'Medicines' }));
    await user.click(within(warning()!).getByRole('button', { name: 'Leave' }));
    await screen.findByRole('heading', { name: 'Medicines' });
    expect(document.body.innerHTML).not.toContain('SCR');
});

test('unprinted labels stop the sign-out too', async () => {
    const { server, user } = await open();
    await make(user, '2');
    await screen.findByText(SCRATCH);
    await user.click(screen.getByRole('button', { name: 'Sign out' }));
    expect(warning()).not.toBeNull();
    expect(server.to('POST /auth/logout')).toHaveLength(0);
    await user.click(within(warning()!).getByRole('button', { name: 'Leave' }));
    await screen.findByLabelText('Password');
    expect(server.to('POST /auth/logout')).toHaveLength(1);
});

test('labels survive the end of the session, and go without a warning when another person signs in', async () => {
    const { server, user } = await open({ 'POST /auth/login': person('MANUFACTURER') });
    await make(user, '2');
    await screen.findByText(SCRATCH);
    async function signInAs(role: string) {
        server.answers['GET /auth/me'] = signedOut;
        await act(async () => void window.dispatchEvent(new Event('focus')));
        server.answers['GET /auth/me'] = server.answers['POST /auth/login'] = person(role);
        await user.type(await screen.findByLabelText('Password'), 'a password');
        await user.click(screen.getByRole('button', { name: 'Sign in' }));
    }
    await signInAs('MANUFACTURER');
    expect(screen.getByText(SCRATCH)).toBeDefined();
    server.answers['GET /units'] = { status: 200, json: [] };
    await signInAs('PHARMACY');
    await screen.findByRole('heading', { name: 'Stock' });
    expect(warning()).toBeNull();
    expect(document.body.innerHTML).not.toContain('SCR');
});

test('a scratch code is only in the text of the page: not in the cache, the address, an attribute or the console', async () => {
    const log = vi.spyOn(console, 'log');
    const { client, user } = await open();
    await make(user, '2');
    await screen.findByText(SCRATCH);
    const kept = JSON.stringify([
        client.getQueryCache().getAll().map(({ state, queryKey }) => [state, queryKey]),
        client.getMutationCache().getAll().map(({ state }) => state),
    ]);
    expect(kept).toContain('DEMO-001');
    expect(kept).not.toMatch(/SCR|payload/);
    expect(window.location.href + JSON.stringify(window.history.state) + document.title).not.toMatch(/SCR|payload/);
    const attributes = [...document.querySelectorAll('*')].flatMap(element => [...element.attributes].map(({ value }) => value));
    expect(attributes.join(' ')).not.toMatch(/SCR|payload/);
    expect(log).not.toHaveBeenCalled();
    expect(window.localStorage.length + window.sessionStorage.length).toBe(0);
});

test('a lost answer: asking again uses the same key, shows the packs and says that the labels are lost', async () => {
    const { server, user } = await open({ [UNITS]: noConnection });
    await make(user, '2');
    const dialog = within(screen.getByRole('dialog', { name: 'Make packs' }));
    await dialog.findByText('Outcome not known');
    // Another number would be a second set.
    expect(dialog.queryByLabelText('Number of packs')).toBeNull();
    expect(asksBeforeClosing()).toBe(true);

    server.answers[UNITS] = { status: 201, json: group(2, { labels: null, message: 'labels are shown only once' }) };
    await user.click(dialog.getByRole('button', { name: 'Ask again' }));
    await screen.findByText('2 packs were made, but the labels are lost');
    expect(screen.getByText(/labels are shown only once/)).toBeDefined();
    for (const { unitCode } of labels(2)) {
        expect(screen.getByText(unitCode)).toBeDefined();
    }
    expect(asksBeforeClosing()).toBe(false);

    server.answers[UNITS] = { status: 201, json: group(2) };
    await user.click(screen.getByRole('button', { name: 'Make new packs' }));
    await user.type(screen.getByLabelText('Number of packs'), '2');
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Make packs' }));
    await screen.findByText(SCRATCH);
    const [first, repeated, fresh] = keys(server);
    expect(repeated).toBe(first);
    expect(fresh).not.toBe(first);
});

test('lost labels of packs that the ledger has not confirmed are not called made', async () => {
    await open({ [UNITS]: { status: 202, json: group(2, { status: 'PENDING', labels: null, message: 'not settled yet' }) } }).then(({ user }) => make(user, '2'));
    await screen.findByText('Waiting for ledger, and the labels are lost');
    expect(document.body.textContent).not.toMatch(/packs were made/);
    expect(screen.getByRole('button', { name: 'Make new packs' })).toBeDefined();
});

test('closing the window keeps an unclear outcome on the page, with its warning', async () => {
    const { user } = await open({ [UNITS]: noConnection });
    await make(user, '2');
    await screen.findByText('Outcome not known');
    await user.click(screen.getByRole('button', { name: 'Close' }));
    expect(screen.getByRole('button', { name: 'Ask again' })).toBeDefined();
    await user.click(screen.getByRole('link', { name: 'Batches' }));
    expect(warning()!.textContent).toMatch(/Nobody knows yet.*scratch codes/);
});

test('an answer that comes while the question is open keeps the user on the page', async () => {
    const answer = later<Answer>();
    const { server, user } = await open({ [UNITS]: () => answer.promise });
    await make(user, '2');
    await user.click(screen.getByRole('link', { name: 'Batches', hidden: true }));
    expect(warning()!.textContent).toMatch(/still being sent.*scratch codes/);
    await act(async () => answer.settle(refusal(409, 'RECALLED')));
    expect(warning()).toBeNull();
    expect(screen.getByText('Not done')).toBeDefined();
    expect(window.location.pathname).toBe('/batches/batch-1');
    // The old question is over: it does not come back with the next attempt.
    server.answers[UNITS] = noConnection;
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Make packs' }));
    await screen.findByText('Outcome not known');
    expect(warning()).toBeNull();
});

test('a question about leaving is closed when its reason changes, so that "Leave" answers no other question', async () => {
    const answer = later<Answer>();
    const { user } = await open({ [UNITS]: () => answer.promise });
    await make(user, '2');
    await user.click(screen.getByRole('link', { name: 'Batches', hidden: true }));
    expect(warning()).not.toBeNull();
    await act(async () => answer.settle({ status: 201, json: group(2) }));
    expect(screen.getByText(SCRATCH)).toBeDefined();
    expect(warning()).toBeNull();
    await user.click(screen.getByRole('link', { name: 'Batches' }));
    expect(warning()!.textContent).toMatch(/labels are not marked as printed/);
});

test.each([['an ended session', signedOut], ['a changed session', refusal(403, 'CSRF_FAILED')]])(
    'after %s the number in the form is sent, not the one from before', async (_, answer) => {
        const { server, user } = await open({ [UNITS]: answer, 'POST /auth/login': person('MANUFACTURER') });
        await make(user, '20');
        await screen.findByText('Not done');
        if (answer === signedOut) {
            await user.type(await screen.findByLabelText('Password'), 'a password');
            await user.click(screen.getByRole('button', { name: 'Sign in' }));
        }
        const dialog = within(screen.getByRole('dialog', { name: 'Make packs' }));
        // It would send 20 whatever the field says.
        expect(dialog.queryByRole('button', { name: 'Send again' })).toBeNull();
        // Unchanged content keeps its key.
        await user.click(dialog.getByRole('button', { name: 'Make packs' }));
        const [first, unchanged] = keys(server);
        expect(unchanged).toBe(first);
        if (answer === signedOut) {
            await user.type(await screen.findByLabelText('Password'), 'a password');
            await user.click(screen.getByRole('button', { name: 'Sign in' }));
        }
        server.answers[UNITS] = { status: 201, json: group(2) };
        await user.clear(dialog.getByLabelText('Number of packs'));
        await user.type(dialog.getByLabelText('Number of packs'), '2');
        await user.click(dialog.getByRole('button', { name: 'Make packs' }));
        await screen.findByText(SCRATCH);
        expect(server.to(UNITS).map(({ body }) => (body as { count: number }).count)).toEqual([20, 20, 2]);
    });

test('labels that are not printed stay when the same person signs in in another tab', async () => {
    const { server, user } = await open();
    await make(user, '2');
    await screen.findByText(SCRATCH);
    const comeBack = () => act(async () => void window.dispatchEvent(new Event('focus')));
    server.answers['GET /auth/me'] = signedOut;
    await comeBack();
    await screen.findByRole('dialog', { name: 'Your session has ended' });
    server.answers['GET /auth/me'] = person('MANUFACTURER');
    await comeBack();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByText(SCRATCH)).toBeDefined();
    expect(asksBeforeClosing()).toBe(true);
});

test('packs that an operator must check: the notice stays until it is noted, then the same number is a new request', async () => {
    const { server, user } = await open({ [UNITS]: refusal(409, 'NOT_ON_LEDGER') });
    await make(user, '2');
    await screen.findByText(/tell the operator/);
    await user.click(screen.getByRole('button', { name: 'I have noted this' }));
    expect(screen.queryByText('Outcome not known')).toBeNull();
    expect(asksBeforeClosing()).toBe(false);
    server.answers[UNITS] = { status: 201, json: group(2) };
    await make(user, '2');
    await screen.findByText(SCRATCH);
    const [first, second] = keys(server);
    expect(second).not.toBe(first);
});

test('a batch whose medicine is not in the list says so', async () => {
    window.history.replaceState(null, '', '/batches/batch-1');
    fakeApi({ 'GET /auth/me': person('REGULATOR'), 'GET /batches/batch-1': { status: 200, json: batch() }, 'GET /medicines': { status: 200, json: [] } });
    render(<App client={createQueryClient()}/>);
    await screen.findByText(/medicine of this batch is not in the list/);
});

test('202: every label is marked, and the next set of the same size gets its own key', async () => {
    const pending = { status: 202, json: group(2, { status: 'PENDING', message: 'not yet' }) };
    const { server, user } = await open({ [UNITS]: pending });
    await make(user, '2');
    await screen.findByText('The ledger has not confirmed these packs yet.');
    for (const label of screen.getAllByRole('listitem')) {
        expect(label.textContent).toContain('NOT CONFIRMED, DO NOT USE');
    }
    await sayPrinted(user);
    await make(user, '2');
    await screen.findByText(SCRATCH);
    const [first, second] = keys(server);
    expect(second).not.toBe(first);
});

const PENDING = { status: 202, json: group(2, { status: 'PENDING', message: 'not yet' }) };
const again = (status: 201 | 202, more = {}) =>
    ({ status, json: group(2, { status: status === 201 ? 'COMMITTED' : 'PENDING', labels: null, message: 'once', ...more }) });
const marks = () => screen.queryAllByText(/NOT CONFIRMED,/, { selector: 'li p' }).length;
const askAgain = (user: User) => user.click(screen.getByRole('button', { name: 'Ask again' }));

async function openWaiting(more: Parameters<typeof fakeApi>[0] = {}) {
    const all = await open({ [UNITS]: PENDING, ...more });
    await make(all.user, '2');
    await screen.findByText('The ledger has not confirmed these packs yet.');
    expect(marks()).toBe(2);
    return all;
}
function expectSheetWithMark() {
    expect(screen.getByText(SCRATCH)).toBeDefined();
    expect(marks()).toBe(2);
    expect(asksBeforeClosing()).toBe(true);
}

test('unconfirmed labels stay, marked, through every unclear answer, and lose the mark once the ledger has them', async () => {
    const { server, user } = await openWaiting({ 'POST /auth/login': person('MANUFACTURER') });
    expect(screen.getByText(/bash app.sh reconcile/)).toBeDefined();

    const answer = later<Answer>();
    server.answers[UNITS] = () => answer.promise;
    await askAgain(user);
    expectSheetWithMark();
    expect(screen.getByText('Asking.')).toBeDefined();
    await act(async () => answer.settle(again(202)));
    expectSheetWithMark();
    expect(screen.getByText('Asked again: still not confirmed.')).toBeDefined();

    server.answers[UNITS] = noConnection;
    await askAgain(user);
    await screen.findByText(/server did not answer/);
    expectSheetWithMark();

    server.answers[UNITS] = refusal(403, 'CSRF_FAILED');
    await askAgain(user);
    await screen.findByText(/sign-in had ended or changed/);
    expectSheetWithMark();

    server.answers[UNITS] = signedOut;
    await askAgain(user);
    await user.type(await screen.findByLabelText('Password'), 'a password');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(screen.getByText(/sign-in had ended or changed/)).toBeDefined();
    expectSheetWithMark();

    server.answers[UNITS] = again(201);
    await askAgain(user);
    await screen.findByText('The ledger has confirmed these packs.');
    expect(screen.getByText(/[Dd]estroy any sheet .* mark/)).toBeDefined();
    expect(screen.getByText(SCRATCH)).toBeDefined();
    expect(marks()).toBe(0);
    expect(screen.queryByRole('button', { name: 'Ask again' })).toBeNull();
    // Still not printed.
    expect(asksBeforeClosing()).toBe(true);
    expect(new Set(keys(server)).size).toBe(1);
    expect(server.to(UNITS).every(({ body }) => (body as { count: number }).count === 2)).toBe(true);
});

test.each([['NOT_ON_LEDGER', 409], ['OPERATOR_CHECK_NEEDED', 500], ['LEDGER_UNAVAILABLE', 503]])(
    '%s after asking again takes the sheet away and says what to do with printed labels', async (code, status) => {
        const { server, user } = await openWaiting();
        server.answers[UNITS] = refusal(status, code);
        await askAgain(user);
        await screen.findByText('Do not use these labels');
        expect(document.body.innerHTML).not.toContain('SCR');
        expect(screen.queryByRole('button', { name: 'Print sheet' })).toBeNull();
        const text = document.body.textContent;
        expect(text).toMatch(/[Dd]estroy every printed one/);
        expect(text).toMatch(/tell the operator/i);
        // Nobody can be sure of that.
        expect(text).not.toMatch(/no packs were made|were not made|nothing was written/);
        await user.click(screen.getByRole('button', { name: 'Back to the batch' }));
        expect(screen.getByRole('button', { name: 'Make packs' })).toBeDefined();
        expect(asksBeforeClosing()).toBe(false);
    });

test.each([
    ['other units', { unitCodes: ['OTHER-1', 'OTHER-2'] }],
    ['one unit less', { unitCodes: [labels(1)[0].unitCode] }],
    ['other units with labels', { unitCodes: ['OTHER-1'], labels: [{ ...labels(1)[0], unitCode: 'OTHER-1' }] }],
])('a confirmation for %s never removes the mark', async (_, more) => {
    const { server, user } = await openWaiting();
    server.answers[UNITS] = again(201, more);
    await askAgain(user);
    await screen.findByText('The answer does not fit these labels');
    expectSheetWithMark();
});

const printedQuestion = () => screen.queryByRole('dialog', { name: 'Are all labels printed?' });

test.each([
    ['confirms the packs', again(201), 'The ledger has confirmed these packs.'],
    ['confirms other packs', again(201, { unitCodes: ['OTHER-1', 'OTHER-2'] }), 'The answer does not fit these labels'],
])('the question about printing closes when the ledger %s behind it', async (_, settled, title) => {
    const { server, user } = await openWaiting();
    const answer = later<Answer>();
    server.answers[UNITS] = () => answer.promise;
    await askAgain(user);
    await user.click(screen.getByRole('button', { name: 'I have printed them' }));
    expect(printedQuestion()).not.toBeNull();
    await act(async () => answer.settle(settled));
    expect(screen.getByText(title)).toBeDefined();
    expect(printedQuestion()).toBeNull();
    expect(screen.getByText(SCRATCH)).toBeDefined();
});

test('while the packs are not confirmed, the question says what "Yes" ends; afterwards it does not', async () => {
    const { server, user } = await openWaiting();
    await user.click(screen.getByRole('button', { name: 'I have printed them' }));
    expect(printedQuestion()!.textContent).toMatch(/cannot ask the ledger again here.*labels without the mark.*stock shows later/);
    await user.click(screen.getByRole('button', { name: 'Not yet' }));
    server.answers[UNITS] = again(201);
    await askAgain(user);
    await screen.findByText('The ledger has confirmed these packs.');
    await user.click(screen.getByRole('button', { name: 'I have printed them' }));
    expect(printedQuestion()!.textContent).not.toMatch(/ask the ledger again/);
});

test.each(['', '0', '101', '1.5', '-3'])('"%s" packs are not sent', async count => {
    const { server, user } = await open();
    await user.click(screen.getByRole('button', { name: 'Make packs' }));
    const field = screen.getByLabelText('Number of packs');
    if (count) {
        await user.type(field, count);
    }
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Make packs' }));
    expect(screen.getByText('Enter a whole number from 1 to 100.')).toBeDefined();
    expect(document.activeElement).toBe(field);
    expect(server.to(UNITS)).toHaveLength(0);
});

test.each<[string, Partial<Schemas['BatchOut']>, RegExp]>([
    ['recalled', { recallStatus: 'RECALLED' }, /batch is recalled/],
    ['not yet registered', { status: 'PENDING', pending: true }, /not confirmed this batch yet/],
    ['waiting for another change', { pending: true }, /change of this batch is waiting/],
    ['expired', { expiryDate: '2020-01-01' }, /has expired/],
])('a batch that is %s makes no packs, and the page says why', async (_, of, why) => {
    await open({}, of);
    const button = screen.getByRole('button', { name: 'Make packs' });
    expect(button).toHaveProperty('disabled', true);
    expect(document.getElementById(button.getAttribute('aria-describedby')!)!.textContent).toMatch(why);
});

test('a recall that is only requested stops nothing, and neither does the last day', async () => {
    await open({}, { recallStatus: 'REQUESTED', expiryDate: new Date().toISOString().slice(0, 10) });
    expect(screen.getByText('Recall requested')).toBeDefined();
    expect(screen.getByRole('button', { name: 'Make packs' })).toHaveProperty('disabled', false);
});

test('the regulator reads a batch and makes no packs', async () => {
    await open({}, {}, 'REGULATOR');
    expect(screen.getByText('500 mg tablet')).toBeDefined();
    expect(screen.queryByRole('button', { name: 'Make packs' })).toBeNull();
});
