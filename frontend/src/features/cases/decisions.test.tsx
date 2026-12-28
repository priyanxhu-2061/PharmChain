import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import { App } from '../../App';
import { createQueryClient } from '../../api/queryClient';
import { type Answer, fakeApi, later, noConnection, person, refusal, signedOut } from '../../test/fakeApi';
import { alert, closedCase, examined, openCase } from '../../test/review';
import { code, organisations } from '../../test/trade';

const GET = `GET /alerts/${code(1)}`;
const OPEN = 'POST /investigations';
const CLOSE = 'POST /investigations/case-1/close';
type Pack = Parameters<typeof examined>[0];
type User = ReturnType<typeof userEvent.setup>;
const pack = (more: Pack = {}): Answer => ({ status: 200, json: examined(more) });
const withCase = (more = {}) => pack({ cases: [openCase(more)] });
const closed = (more = {}) => pack({ cases: [closedCase(more)], openAlerts: [], settledAlerts: [alert({ caseId: 'case-1' })] });

async function open(first: Answer, answers: Parameters<typeof fakeApi>[0] = {}, client = createQueryClient()) {
    window.history.replaceState(null, '', `/alerts/${code(1)}`);
    const server = fakeApi({ 'GET /auth/me': person('REGULATOR'), [GET]: first, 'GET /organisations': { status: 200, json: organisations() }, ...answers });
    render(<App client={client}/>);
    await screen.findByRole('region', { name: 'The pack' });
    return { server, user: userEvent.setup() };
}
const button = (name: string) => screen.queryByRole('button', { name });
const dialog = () => within(screen.getByRole('dialog'));
async function openIt(user: User) {
    await user.click(button('Open a case')!);
    await user.click(dialog().getByRole('button', { name: 'Open the case' }));
}
async function fill(user: User, decision = 'No copy found', reason = 'Both phones are theirs.') {
    await user.click(button('Close the case')!);
    await user.click(dialog().getByRole('radio', { name: decision }));
    fireEvent.change(dialog().getByLabelText('Reason'), { target: { value: reason } });
}
const send = (user: User) => user.click(dialog().getByRole('button', { name: 'Close the case' }));
const reason = () => dialog().getByLabelText<HTMLTextAreaElement>('Reason').value;
const page = () => document.body.textContent!;

test('a case is opened once, and the page then offers to close it', async () => {
    const { server, user } = await open(pack(), { [OPEN]: { status: 201, json: openCase() } });
    await user.click(button('Open a case')!);
    server.answers[GET] = withCase();
    const yes = dialog().getByRole('button', { name: 'Open the case' });
    fireEvent.click(yes);
    fireEvent.click(yes);
    await screen.findByText('You have opened a case.');
    expect(server.to(OPEN).map(({ body }) => body)).toEqual([{ unitCode: code(1) }]);
    await screen.findByRole('button', { name: 'Close the case' });
    expect(button('Open a case')).toBeNull();
    expect(screen.queryByRole('dialog')).toBeNull();
});

test('closing needs one of three decisions, each with its meaning, and a reason', async () => {
    const { server, user } = await open(withCase());
    await user.click(button('Close the case')!);
    expect(dialog().getAllByRole('radio').map(each => (each as HTMLInputElement).checked)).toEqual([false, false, false]);
    for (const [name, meaning] of [['No copy found', /honest explanation/], ['Suspected copy', /copy is likely.*Nothing is asked for by itself/], ['Inconclusive', /could not be decided/]] as const) {
        const radio = dialog().getByRole('radio', { name });
        expect(document.getElementById(radio.getAttribute('aria-describedby')!)!.textContent).toMatch(meaning);
    }
    await send(user);
    expect(dialog().getByText('Choose a decision.')).toBeDefined();
    expect(dialog().getByText('Write a reason.')).toBeDefined();
    expect(document.activeElement).toBe(dialog().getByRole('radiogroup'));
    await user.click(dialog().getByRole('radio', { name: 'Inconclusive' }));
    expect(dialog().queryByText('Choose a decision.')).toBeNull();
    fireEvent.change(dialog().getByLabelText('Reason'), { target: { value: 'x'.repeat(2001) } });
    await send(user);
    expect(dialog().getByText('Write at most 2,000 characters.')).toBeDefined();
    expect(server.to(CLOSE)).toHaveLength(0);
});

test('the decision and the reason are sent, and the pack is shown again with what was settled', async () => {
    const { server, user } = await open(withCase(), { [CLOSE]: { status: 200, json: closedCase() } });
    await fill(user, 'Suspected copy', `  ${'x'.repeat(2000)}\n`);
    server.answers[GET] = pack({
        cases: [closedCase({ decision: 'SUSPECTED_COPY' })], openAlerts: [],
        // The second one came in while the reason was being written.
        settledAlerts: [alert({ caseId: 'case-1' }), alert({ rule: 'R4', severity: 'MEDIUM', evidence: { devices: 4 }, caseId: 'case-1' })],
    });
    await send(user);
    await screen.findByText('You have closed the case.');
    expect(server.to(CLOSE).map(({ body }) => body)).toEqual([{ decision: 'SUSPECTED_COPY', notes: 'x'.repeat(2000) }]);
    await screen.findByText(/checked from 4 devices/);
    expect(await screen.findByRole('link', { name: 'Ask for a recall of batch DEMO-001' })).toBeDefined();
    expect(server.calls.filter(({ method }) => method === 'POST')).toHaveLength(1);
});

// --- Nobody knows what became of the request ---

test.each([['no answer', noConnection], ['a 503', refusal(503, 'DATABASE_UNAVAILABLE')]])(
    'closing with %s: the pack is read again, and shows that it was done', async (_, lost) => {
        const read = later<Answer>();
        const { server, user } = await open(withCase(), { [CLOSE]: lost });
        await fill(user);
        server.answers[GET] = () => read.promise;
        await send(user);
        await screen.findByText('Outcome not known');
        expect(page()).toMatch(/may or may not have been done.*being read again/);
        expect(page()).not.toMatch(/[Nn]othing was changed|Not done/);
        expect(button('Ask again')).toBeNull();
        await act(async () => read.settle(closed()));
        const notice = (await screen.findByText('This case is closed')).closest('[role=status]')!;
        expect(notice.textContent).toMatch(/No copy found.*regulator@medishield\.example \(you\).*2026-12-28/);
        expect(screen.queryByRole('dialog')).toBeNull();
        expect(server.to(CLOSE)).toHaveLength(1);
    });

test('closing without an answer that shows as not done keeps what was typed, and never says that nothing changed', async () => {
    const { server, user } = await open(withCase(), { [CLOSE]: noConnection });
    await fill(user);
    await send(user);
    await screen.findByText(/still shows this case as open/);
    expect(screen.getByText('Outcome not known')).toBeDefined();
    expect(page()).not.toMatch(/[Nn]othing was changed|Not done/);
    await user.click(await screen.findByRole('button', { name: 'Close the case' }));
    expect(reason()).toBe('Both phones are theirs.');
    expect(dialog().getByRole<HTMLInputElement>('radio', { name: 'No copy found' }).checked).toBe(true);
    // The first request was done after all, only later.
    server.answers[CLOSE] = refusal(409, 'CASE_CLOSED');
    server.answers[GET] = closed();
    await send(user);
    await screen.findByText('This case is closed');
});

test('opening without an answer is found out in the same way', async () => {
    const { server, user } = await open(pack(), { [OPEN]: noConnection });
    await openIt(user);
    await screen.findByText(/shows no open case/);
    expect(screen.getByText('Outcome not known')).toBeDefined();
    server.answers[GET] = withCase();
    await openIt(user);
    const notice = (await screen.findByText('This pack has an open case')).closest('[role=status]')!;
    expect(notice.textContent).toMatch(/regulator@medishield\.example \(you\)/);
    expect(page()).not.toMatch(/nothing was changed/i);
});

test('if the pack cannot be read either, the page says so and lets the user read again', async () => {
    const { server, user } = await open(withCase(), { [CLOSE]: noConnection });
    await fill(user);
    server.answers[GET] = noConnection;
    await send(user);
    await user.click(await dialog().findByRole('button', { name: 'Read again' }));
    server.answers[GET] = closed();
    await user.click(await dialog().findByRole('button', { name: 'Read again' }));
    await screen.findByText('This case is closed');
});

test('an older case that is closed does not stand for the one that was to be closed', async () => {
    const both = pack({ cases: [openCase(), closedCase({ id: 'case-0' })] });
    const { user } = await open(both, { [CLOSE]: noConnection });
    await fill(user);
    await send(user);
    await screen.findByText(/still shows this case as open/);
    expect(screen.queryByText('This case is closed')).toBeNull();
    await user.click(await screen.findByRole('button', { name: 'Close the case' }));
    expect(reason()).toBe('Both phones are theirs.');
});

test.each<[string, Answer, string]>([['done', closed(), 'This case is closed'], ['not done', withCase(), 'Outcome not known']])(
    'after a lost answer that shows as %s the focus goes to the notice', async (_, now, title) => {
        const { server, user } = await open(withCase(), { [CLOSE]: noConnection });
        await fill(user);
        server.answers[GET] = now;
        await send(user);
        await screen.findByText(/so the pack was read again/);
        expect(document.activeElement).not.toBe(document.body);
        expect(document.activeElement!.textContent).toContain(title);
    });

// --- Stopped by the time limit, and the window stays ---

async function stoppedWhileOpen() {
    const client = createQueryClient();
    const { server, user } = await open(withCase(), { [CLOSE]: refusal(409, 'CONFLICT') }, client);
    await fill(user);
    await send(user);
    await dialog().findByText(/this request changed nothing.*still here/i);
    return { server, user, readAgain: () => act(() => client.invalidateQueries()) };
}
const typeMore = () => fireEvent.change(dialog().getByLabelText('Reason'), { target: { value: 'Both phones are theirs. More.' } });

test.each<[string, (user: User) => unknown]>([
    ['the reason', typeMore],
    ['the decision', user => user.click(dialog().getByRole('radio', { name: 'Suspected copy' }))],
])('a case that shows as closed after %s was changed in the window is reported once', async (_, change) => {
    const { server, user, readAgain } = await stoppedWhileOpen();
    await change(user);
    server.answers[GET] = closed({ closedBy: 'other@regulator.example' });
    await readAgain();
    const notice = (await screen.findByText('This case is closed')).closest('[role=status]')!;
    expect(notice.textContent).toMatch(/other@regulator\.example.*took too long and was stopped/);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(page()).not.toMatch(/changed nothing|Not done|still here/);
    // What was found stays, also after further readings.
    await readAgain();
    expect(screen.getAllByText('This case is closed')).toHaveLength(1);
    expect(server.to(CLOSE)).toHaveLength(1);
});

test('if the pack cannot be read after a closing that took too long, the window keeps the notes and claims nothing', async () => {
    const { server, user } = await open(withCase(), { [CLOSE]: refusal(409, 'CONFLICT') });
    await fill(user);
    server.answers[GET] = noConnection;
    await send(user);
    const again = await dialog().findByRole('button', { name: 'Read again' });
    expect(reason()).toBe('Both phones are theirs.');
    expect(dialog().getByRole<HTMLInputElement>('radio', { name: 'No copy found' }).checked).toBe(true);
    expect(page()).not.toMatch(/This case is closed|You have closed|still shows this case|Another one closed/);
    await send(user);
    expect(server.to(CLOSE)).toHaveLength(1);
    server.answers[GET] = closed();
    await user.click(again);
    await screen.findByText('This case is closed');
});

// --- Another pack, and one that is gone ---

function goTo(number: number) {
    act(() => {
        // With the place in the history that the router itself writes.
        const { idx = 0 } = (window.history.state ?? {}) as { idx?: number };
        window.history.pushState({ usr: null, key: `pack-${idx + 1}`, idx: idx + 1 }, '', `/alerts/${code(number)}`);
        window.dispatchEvent(new PopStateEvent('popstate'));
    });
    return screen.findByText(code(number), { selector: 'code' });
}

test('the result and the window of one pack do not go on to the next one', async () => {
    const second = { [`GET /alerts/${code(2)}`]: { status: 200, json: examined({ unitCode: code(2) }) } };
    const { user } = await open(pack(), { [OPEN]: { status: 201, json: openCase() }, ...second });
    await openIt(user);
    await screen.findByText('You have opened a case.');
    await goTo(2);
    expect(screen.queryByText('You have opened a case.')).toBeNull();
    await user.click(await screen.findByRole('button', { name: 'Open a case' }));
    await goTo(1);
    await screen.findByRole('button', { name: 'Open a case' });
    expect(screen.queryByRole('dialog')).toBeNull();
});

test('for a pack that is gone since it was read nothing is offered', async () => {
    const client = createQueryClient();
    const { server } = await open(pack(), {}, client);
    expect(button('Open a case')).not.toBeNull();
    server.answers[GET] = refusal(404, 'NOT_FOUND');
    await act(() => client.invalidateQueries());
    await screen.findByText('The newest data could not be read');
    expect(button('Open a case')).toBeNull();
});

// --- Somebody else was there ---

test('a case that was closed already is shown with its decision, person and time', async () => {
    const { server, user } = await open(withCase(), { [CLOSE]: refusal(409, 'CASE_CLOSED') });
    await fill(user);
    server.answers[GET] = closed({ decision: 'INCONCLUSIVE', closedBy: 'other@regulator.example' });
    await send(user);
    const notice = (await screen.findByText('This case is closed')).closest('[role=status]')!;
    expect(notice.textContent).toMatch(/Inconclusive.*other@regulator\.example.*2026-12-28/);
    expect(notice.textContent).not.toMatch(/\(you\)|nothing was changed/);
    expect(button('Close the case')).toBeNull();
    expect(await screen.findByRole('button', { name: 'Open a case' })).toBeDefined();
});

test('a case that was opened already is shown with its person and time', async () => {
    const { server, user } = await open(pack(), { [OPEN]: refusal(409, 'CASE_OPEN') });
    server.answers[GET] = withCase({ openedBy: 'other@regulator.example' });
    await openIt(user);
    const notice = (await screen.findByText('This pack has an open case')).closest('[role=status]')!;
    expect(notice.textContent).toMatch(/other@regulator\.example.*2026-12-28/);
    expect(await screen.findByRole('button', { name: 'Close the case' })).toBeDefined();
});

test('a window that is open while another person settles this case does not go on to the next one', async () => {
    const { server, user } = await open(withCase(), { [CLOSE]: refusal(409, 'CONFLICT') });
    await fill(user);
    server.answers[GET] = pack({ cases: [openCase({ id: 'case-2' }), closedCase({ decision: 'INCONCLUSIVE', closedBy: 'other@regulator.example' })] });
    await send(user);
    const notice = (await screen.findByText('This case is closed')).closest('[role=status]')!;
    expect(notice.textContent).toMatch(/Inconclusive.*other@regulator\.example.*2026-12-28.*took too long and was stopped\. Another one closed the case/);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(page()).not.toMatch(/[Nn]othing was changed|Not done|still here|request came/);
    expect(document.activeElement!.textContent).toContain('This case is closed');
    await user.click(await screen.findByRole('button', { name: 'Close the case' }));
    expect(reason()).toBe('');
});

test('a closing that took too long says so, and what was typed stays in the window', async () => {
    const { server, user } = await open(withCase(), { [CLOSE]: refusal(409, 'CONFLICT') });
    await fill(user);
    await send(user);
    await dialog().findByText(/took too long.*this request changed nothing.*still here/i);
    expect(reason()).toBe('Both phones are theirs.');
    server.answers[CLOSE] = { status: 200, json: closedCase() };
    await waitFor(() => expect(dialog().getByRole('button', { name: 'Close the case' }).getAttribute('aria-disabled')).toBe('false'));
    server.answers[GET] = closed();
    await send(user);
    await screen.findByText('You have closed the case.');
});

test('a session that ended keeps the window and what was typed', async () => {
    const { user } = await open(withCase(), { [CLOSE]: signedOut });
    await fill(user);
    await send(user);
    await screen.findByRole('dialog', { name: 'Your session has ended' });
    expect(screen.getByLabelText<HTMLTextAreaElement>('Reason').value).toBe('Both phones are theirs.');
});

test('a pack that waits for the ledger says so', async () => {
    const { user } = await open(pack(), { [OPEN]: refusal(409, 'UNIT_NOT_READY') });
    await openIt(user);
    await dialog().findByText(/still waiting for the ledger/);
});
