import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test, vi } from 'vitest';
import { App } from '../../App';
import { createQueryClient } from '../../api/queryClient';
import { type Answer, fakeApi, later, noConnection, person, refusal, signedOut } from '../../test/fakeApi';
import { member } from '../../test/trade';

const ADD = 'POST /users';
const GET = 'GET /users';
const SECRET = 'a-long-password-1';
type User = ReturnType<typeof userEvent.setup>;
const me = member('me', { id: 'id-PHARMACY', isAdmin: true });
const anna = member('anna');
const CHANGE = `PATCH /users/${anna.id}`;
const OWN = `PATCH /users/${me.id}`;
const listed = (...users: object[]): Answer => ({ status: 200, json: users });
const row = (more = {}): Answer => ({ status: 200, json: { ...anna, ...more } });

async function open(answers: Parameters<typeof fakeApi>[0] = {}, users = [anna, me]) {
    window.history.replaceState(null, '', '/users');
    const server = fakeApi({ 'GET /auth/me': person('PHARMACY', { email: me.email }), [GET]: listed(...users), 'GET /units': { status: 200, json: [] }, ...answers });
    const client = createQueryClient();
    render(<App client={client}/>);
    await screen.findByRole('table');
    return { server, client, user: userEvent.setup() };
}
const rowOf = (email: string) => screen.getByText(email, { selector: 'td *' }).closest('tr')!;
// On a phone the buttons stand below the address, so each is there twice, and CSS shows one.
const actionsOf = (email: string) => [...new Set(within(rowOf(email)).getAllByRole('button').filter(each => each.ariaDisabled !== 'true').map(each => each.textContent))];
const press = (user: User, email: string, name: string) => user.click(within(rowOf(email)).getAllByRole('button', { name: new RegExp(`^${name}`) })[0]);
const dialog = () => within(screen.getByRole('dialog'));
const password = () => dialog().getByLabelText<HTMLInputElement>(/^(New password|Password)/);
const addButton = () => screen.getByRole('button', { name: 'Add user' });
async function fill(user: User, email = 'new@medishield.example', secret = SECRET) {
    await user.click(addButton());
    await user.type(dialog().getByLabelText('Email address'), email);
    await user.type(password(), secret);
}
const send = (user: User, name = 'Add') => user.click(dialog().getByRole('button', { name }));
// Everywhere that a page could leave it.
const traces = (client: ReturnType<typeof createQueryClient>) => JSON.stringify(client.getQueryCache().getAll().map(({ state, queryKey }) => [state, queryKey]))
    + document.documentElement.innerHTML + window.location.href + JSON.stringify(window.history.state)
    + [...document.querySelectorAll('input')].map(({ value }) => value).join();

test('the list needs no paging parameters, and the own row offers only a new password', async () => {
    const { server } = await open({}, [anna, member('boss', { isAdmin: true, isActive: false }), me]);
    expect(server.to(GET)[0].path).toBe('/users');
    expect(actionsOf(anna.email)).toEqual(['New password', 'Make admin', 'Deactivate']);
    expect(actionsOf('boss@medishield.example')).toEqual(['New password', 'Remove admin', 'Activate']);
    expect(actionsOf(me.email)).toEqual(['New password']);
    expect(within(rowOf('boss@medishield.example')).getAllByText('Deactivated').length).toBeGreaterThan(0);
    expect(within(rowOf(me.email)).getByText('You')).toBeDefined();
});

test('a user is added once, and the password is nowhere afterwards', async () => {
    const reply = later<Answer>();
    const { server, client, user } = await open({ [ADD]: () => reply.promise });
    await fill(user, ' New@medishield.example ');
    await user.click(dialog().getByLabelText(/^Admin/));
    const add = dialog().getByRole('button', { name: 'Add' });
    fireEvent.click(add);
    fireEvent.click(add);
    server.answers[GET] = listed(anna, me, member('new'));
    await act(async () => reply.settle({ status: 201, json: member('new') }));
    await screen.findByText('The user is added.');
    expect(server.to(ADD).map(({ body }) => body)).toEqual([{ email: 'New@medishield.example', password: SECRET, isAdmin: true }]);
    expect(server.to(ADD)[0].headers.has('Idempotency-Key')).toBe(false);
    await screen.findByText('new@medishield.example');
    expect(traces(client)).not.toContain(SECRET);
    // The next form is empty.
    await user.click(addButton());
    expect([dialog().getByLabelText<HTMLInputElement>('Email address').value, password().value]).toEqual(['', '']);
});

test('the field is for a new password, hidden until the user shows it', async () => {
    const { user } = await open();
    await user.click(addButton());
    expect([password().type, password().autocomplete]).toEqual(['password', 'new-password']);
    await user.click(dialog().getByRole('button', { name: 'Show password' }));
    expect(password().type).toBe('text');
    await user.click(dialog().getByRole('button', { name: 'Hide password' }));
    expect(password().type).toBe('password');
});

test.each([
    ['new@medishield.example', 'eleven-char', 'Enter at least 12 characters.'],
    ['new@medishield.example', 'x'.repeat(129), 'Enter at most 128 characters.'],
    ['no address', SECRET, 'Enter an email address, such as name@example.org.'],
])('%s with a password of wrong length is not sent', async (email, secret, words) => {
    const { server, user } = await open();
    await user.click(addButton());
    fireEvent.change(dialog().getByLabelText('Email address'), { target: { value: email } });
    fireEvent.change(password(), { target: { value: secret } });
    await send(user);
    expect(dialog().getByText(words)).toBeDefined();
    expect(server.to(ADD)).toHaveLength(0);
});

test('a password is not kept after the window closes, nor after a refusal', async () => {
    const { client, user } = await open({ [ADD]: refusal(409, 'ALREADY_USED') });
    await fill(user);
    await user.click(dialog().getByRole('button', { name: 'Close' }));
    expect(traces(client)).not.toContain(SECRET);
    await user.click(addButton());
    expect(password().value).toBe('');
    await user.type(password(), SECRET);
    await send(user);
    await dialog().findByText(/already used/);
    expect(password().value).toBe('');
    expect(dialog().getByLabelText<HTMLInputElement>('Email address').value).toBe('new@medishield.example');
    expect(traces(client)).not.toContain(SECRET);
});

test('after a lost answer the same user is asked for again, and "already used" means most likely done', async () => {
    const { server, client, user } = await open({ [ADD]: noConnection });
    await fill(user);
    await send(user);
    await dialog().findByText('Outcome not known');
    expect(traces(client)).not.toContain(SECRET);
    server.answers[ADD] = refusal(409, 'ALREADY_USED');
    await user.click(dialog().getByRole('button', { name: 'Ask again' }));
    await dialog().findByText('This exists already');
    const [first, second] = server.to(ADD).map(({ body }) => body);
    expect(second).toEqual(first);
    // It is settled. Nothing can send that password again.
    expect(password().value).toBe('');
});

test('when the session ends the typed password stays, and can be sent after the sign-in', async () => {
    const { server, user } = await open({ [ADD]: signedOut });
    await fill(user);
    server.answers[GET] = signedOut;
    await send(user);
    const window = within(await screen.findByRole('dialog', { name: 'Your session has ended' }));
    server.answers['POST /auth/login'] = person('PHARMACY');
    server.answers[ADD] = { status: 201, json: member('new') };
    server.answers[GET] = listed(anna, me);
    await user.type(window.getByLabelText('Password'), 'the-old-one');
    await user.click(window.getByRole('button', { name: 'Sign in' }));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Your session has ended' })).toBeNull());
    await send(user);
    await screen.findByText('The user is added.');
    expect(server.to(ADD)[1].body).toMatchObject({ password: SECRET });
});

test.each<[string, object, string, object, string]>([
    ['Deactivate', {}, 'Deactivate', { isActive: false }, 'anna@medishield.example is deactivated.'],
    ['Activate', { isActive: false }, 'Activate', { isActive: true }, 'anna@medishield.example is active again.'],
    ['Make admin', {}, 'Make admin', { isAdmin: true }, 'anna@medishield.example is an admin now.'],
    ['Remove admin', { isAdmin: true }, 'Remove admin', { isAdmin: false }, 'anna@medishield.example is no admin any more.'],
])('%s asks first, names the user, and sends only that', async (name, more, yes, body, done) => {
    const { server, user } = await open({ [CHANGE]: row({ ...more, ...body }) }, [{ ...anna, ...more }, me]);
    await press(user, anna.email, name);
    expect(screen.getByRole('dialog').textContent).toContain(anna.email);
    expect(server.to(CHANGE)).toHaveLength(0);
    server.answers[GET] = listed({ ...anna, ...more, ...body }, me);
    const button = dialog().getByRole('button', { name: yes });
    fireEvent.click(button);
    fireEvent.click(button);
    await screen.findByText(done);
    expect(server.to(CHANGE).map(call => call.body)).toEqual([body]);
    await waitFor(() => expect(actionsOf(anna.email)).not.toContain(name));
});

// The answer to the change is lost. "read" is what the list gives afterwards.
async function loseAnswer(name: string, before: object, read: Parameters<typeof fakeApi>[0][string]) {
    const opened = await open({ [CHANGE]: noConnection }, [{ ...anna, ...before }, member('ben'), me]);
    await press(opened.user, anna.email, name);
    opened.server.answers[GET] = read;
    await send(opened.user, name);
    return opened;
}

test.each<[string, object, object, string]>([
    ['Activate', { isActive: false }, { isActive: true }, 'anna@medishield.example is active again.'],
    ['Deactivate', {}, { isActive: false }, 'anna@medishield.example is deactivated.'],
    ['Make admin', {}, { isAdmin: true }, 'anna@medishield.example is an admin now.'],
    ['Remove admin', { isAdmin: true }, { isAdmin: false }, 'anna@medishield.example is no admin any more.'],
])('%s with a lost answer: the list shows that it is so', async (name, before, now, words) => {
    const { server } = await loseAnswer(name, before, listed({ ...anna, ...before, ...now }, member('ben'), me));
    await screen.findByText(words);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.queryByText('Outcome not known')).toBeNull();
    expect(actionsOf('ben@medishield.example')).not.toEqual([]);
    expect(server.to(CHANGE)).toHaveLength(1);
});

test.each<[string, object, string]>([
    ['Activate', { isActive: false }, 'anna@medishield.example is deactivated.'],
    ['Deactivate', {}, 'anna@medishield.example is active.'],
    ['Make admin', {}, 'anna@medishield.example is no admin.'],
    ['Remove admin', { isAdmin: true }, 'anna@medishield.example is an admin.'],
])('%s with a lost answer and a change by another admin in between is never repeated', async (name, before, words) => {
    // It was done, and then undone by someone else. The list looks as before.
    const { server, user } = await loseAnswer(name, before, listed({ ...anna, ...before }, member('ben'), me));
    await screen.findByText(words);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.queryByRole('button', { name: /again/i })).toBeNull();
    expect(server.to(CHANGE)).toHaveLength(1);
    // The user decides anew, on the fresh row, and is asked first.
    expect(actionsOf(anna.email)).toContain(name);
    await press(user, anna.email, name);
    expect(screen.queryByText(words)).toBeNull();
    expect(server.to(CHANGE)).toHaveLength(1);
    // The old attempt is dropped: what is now refused was not perhaps done.
    server.answers[CHANGE] = refusal(403, 'CSRF_FAILED');
    await send(user, name);
    await screen.findByText('Not done');
    expect(screen.queryByText('Outcome not known')).toBeNull();
});

test('a user who is gone after a lost answer is not called unchanged', async () => {
    await loseAnswer('Deactivate', {}, listed(member('ben'), me));
    await screen.findByText('anna@medishield.example is not in the list any more.');
});

test('while the list cannot be read after a lost answer nothing is repeated or offered, only read again', async () => {
    const { server, user } = await loseAnswer('Deactivate', {}, refusal(503, 'DATABASE_UNAVAILABLE'));
    await dialog().findByText('Outcome not known');
    const again = await dialog().findByRole('button', { name: 'Read again' });
    expect(dialog().queryByRole('button', { name: 'Ask again' })).toBeNull();
    expect(actionsOf('ben@medishield.example')).toEqual([]);
    server.answers[GET] = listed({ ...anna, isActive: false }, member('ben'), me);
    await user.click(again);
    await screen.findByText('anna@medishield.example is deactivated.');
    expect(server.to(CHANGE)).toHaveLength(1);
});

async function losePassword(email = anna.email, route = CHANGE) {
    const opened = await open({ [route]: noConnection });
    await press(opened.user, email, 'New password');
    await opened.user.type(password(), SECRET);
    await send(opened.user, 'Set password');
    await dialog().findByText('Outcome not known');
    return opened;
}

test('the list cannot tell whether a password was set, so the page says what setting it again does', async () => {
    const { server, client, user } = await losePassword();
    expect(screen.getByRole('dialog').textContent).toMatch(/not known whether the new password of anna@medishield.example is set.*replaces whatever password is there now/);
    // Also once the list has been read again.
    await waitFor(() => expect(server.to(GET).length).toBeGreaterThan(1));
    expect(dialog().getByText('Outcome not known')).toBeDefined();
    server.answers[CHANGE] = row();
    await user.click(dialog().getByRole('button', { name: 'Set it again' }));
    await screen.findByText('The new password of anna@medishield.example is set.');
    expect(server.to(CHANGE).map(({ body }) => body)).toEqual([{ password: SECRET }, { password: SECRET }]);
    expect(traces(client)).not.toContain(SECRET);
});

test('an attempt to set a password can be discarded, and a password set in between stays', async () => {
    const { server, client, user } = await losePassword();
    await user.click(dialog().getByRole('button', { name: 'Discard' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.queryByText('Outcome not known')).toBeNull();
    await waitFor(() => expect(actionsOf(anna.email)).toContain('New password'));
    expect(traces(client)).not.toContain(SECRET);
    await press(user, anna.email, 'New password');
    expect(password().value).toBe('');
    expect(server.to(CHANGE)).toHaveLength(1);
});

test('for the own password, signing in with the new one shows whether it was set', async () => {
    await losePassword(me.email, OWN);
    expect(screen.getByRole('dialog').textContent).toMatch(/not known whether your new password is set.*Sign in with the new password.*shows whether it was set/);
});

test('nothing is offered on a list that is older than the last answer', async () => {
    const read = later<Answer>();
    const { server, user } = await open({ [CHANGE]: refusal(404, 'NOT_FOUND') });
    await press(user, anna.email, 'Deactivate');
    server.answers[GET] = () => read.promise;
    await send(user, 'Deactivate');
    await dialog().findByText(/was not found/);
    expect(actionsOf(anna.email)).toEqual([]);
    fireEvent.click(dialog().getByRole('button', { name: 'Deactivate' }));
    expect(server.to(CHANGE)).toHaveLength(1);
    // The user is gone from the list, and with them the question.
    await act(async () => read.settle(listed(me)));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(screen.getByText(/was not found/)).toBeDefined();
});

test('a new password for another user is sent alone and kept nowhere', async () => {
    const { server, client, user } = await open({ [CHANGE]: row() });
    await press(user, anna.email, 'New password');
    await user.type(password(), SECRET);
    await send(user, 'Set password');
    await screen.findByText('The new password of anna@medishield.example is set.');
    expect(server.to(CHANGE).map(({ body }) => body)).toEqual([{ password: SECRET }]);
    expect(traces(client)).not.toContain(SECRET);
});

test('another password after a refusal is what goes out', async () => {
    const { server, user } = await open({ [CHANGE]: refusal(503, 'LEDGER_UNAVAILABLE') });
    await press(user, anna.email, 'New password');
    await user.type(password(), SECRET);
    await send(user, 'Set password');
    await dialog().findByText('Not done');
    server.answers[CHANGE] = row();
    await waitFor(() => expect(dialog().getByRole('button', { name: 'Set password' }).ariaDisabled).not.toBe('true'));
    await user.type(password(), 'another-password-2');
    await send(user, 'Set password');
    await screen.findByText(/^The new password of anna/);
    expect(server.to(CHANGE)[1].body).toEqual({ password: 'another-password-2' });
});

test('the own new password says that the session ends, and the page asks for the new sign-in', async () => {
    const { server, client, user } = await open();
    await press(user, me.email, 'New password');
    expect(screen.getByRole('dialog').textContent).toMatch(/sign in again .*new password/);
    await user.type(password(), SECRET);
    // The API ends every session of the old password.
    server.answers[OWN] = { status: 200, json: me };
    server.answers[GET] = signedOut;
    await send(user, 'Set password');
    const window = within(await screen.findByRole('dialog', { name: 'Your session has ended' }));
    expect(screen.getByText('Your new password is set. You sign in with it from now on.')).toBeDefined();
    server.answers['POST /auth/login'] = person('PHARMACY');
    server.answers[GET] = listed(anna, me);
    await user.type(window.getByLabelText('Password'), 'typed-again-12');
    await user.click(window.getByRole('button', { name: 'Sign in' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(traces(client)).not.toContain(SECRET);
});

test('a password never reaches the console, also when everything fails', async () => {
    const said = ['log', 'info', 'debug'].map(level => vi.spyOn(console, level as 'log').mockImplementation(() => {}));
    const { user } = await open({ [ADD]: { status: 500, text: 'no JSON' } });
    await fill(user);
    await send(user);
    await dialog().findByText('Outcome not known');
    expect(said.flatMap(spy => spy.mock.calls)).toEqual([]);
});
