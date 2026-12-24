import { useQuery, useQueryClient } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useEffect, useState } from 'react';
import { useBlocker } from 'react-router';
import { expect, test } from 'vitest';
import { App } from '../App';
import { api } from '../api/client';
import { createQueryClient } from '../api/queryClient';
import { useWrite } from '../api/useWrite';
import { WriteResult } from '../components/WriteResult';
import { PAGES } from '../pages';
import { type Answer, fakeApi, later, noConnection, person, refusal, signedOut } from '../test/fakeApi';

const pharmacy = person('PHARMACY');
const distributor = person('DISTRIBUTOR');
let mounted = 0;

// A page as Tasks 4 to 6 will make them: data from the API, typed text, labels in memory only,
// and a warning before it is left.
function Stock() {
    const [text, setText] = useState('');
    const [labels] = useState(() => `labels ${++mounted}`);
    const { data } = useQuery({
        queryKey: ['units'], queryFn: async () => (await api<{ owner: string }>('GET', '/units')).data,
    });
    const queryClient = useQueryClient();
    const write = useWrite(key => api('POST', '/sales', { body: { text }, key }));
    useBlocker(text === 'do not leave');
    useEffect(() => () => {
        mounted -= 1;
    }, []);
    return (
        <>
            <h1>Test stock</h1>
            <p>{labels}</p>
            <p>{data ? `packs of ${data.owner}` : 'no packs'}</p>
            <label>Note <input value={text} onChange={event => setText(event.target.value)}/></label>
            <button onClick={() => void queryClient.invalidateQueries()}>Refresh</button>
            <button onClick={() => write.submit({ text })}>Sell</button>
            <WriteResult write={write} done="Sold"/>
        </>
    );
}
const pages = PAGES.map(page => page.path === '/stock' ? { ...page, view: <Stock/> } : page);

async function open(answers: Parameters<typeof fakeApi>[0], url = '/stock') {
    mounted = 0;
    window.history.replaceState(null, '', url);
    const server = fakeApi({
        'GET /units': { status: 200, json: { owner: 'first' } }, 'POST /auth/logout': { status: 204 }, ...answers,
    });
    const client = createQueryClient();
    render(<App client={client} pages={pages}/>);
    return { server, client, user: userEvent.setup() };
}
const openSignedIn = async (answers: Parameters<typeof fakeApi>[0] = {}) => {
    const all = await open({ 'GET /auth/me': pharmacy, ...answers });
    await screen.findByText('packs of first');
    return all;
};

async function signIn(user: ReturnType<typeof userEvent.setup>, email: string) {
    const field = await screen.findByLabelText('Email address');
    await user.clear(field);
    await user.type(field, email);
    await user.type(screen.getByLabelText('Password'), 'a password');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
}
const comeBack = () => act(async () => void window.dispatchEvent(new Event('focus')));
const signInWindow = () => screen.findByRole('dialog', { name: 'Your session has ended' });
const noWindow = () => waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());

test('without a session there is a sign-in page and no window; signing in opens the page asked for', async () => {
    const { server, user } = await open({ 'GET /auth/me': signedOut, 'POST /auth/login': pharmacy });
    await signIn(user, 'pharmacy@medishield.example');
    await screen.findByText('packs of first');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(server.to('POST /auth/login')[0].body).toEqual({ email: 'pharmacy@medishield.example', password: 'a password' });
    expect(window.location.pathname).toBe('/stock');
});

test('signing in at the front door opens the first page of the role', async () => {
    const { user } = await open({ 'GET /auth/me': signedOut, 'POST /auth/login': person('MANUFACTURER') }, '/');
    await signIn(user, 'manufacturer@medishield.example');
    await screen.findByRole('heading', { name: 'Medicines' });
    expect(window.location.pathname).toBe('/medicines');
});

test('empty fields are named and nothing is sent', async () => {
    const { server, user } = await open({ 'GET /auth/me': signedOut });
    await user.click(await screen.findByRole('button', { name: 'Sign in' }));
    expect(screen.getByLabelText('Email address')).toHaveProperty('ariaInvalid', 'true');
    expect(screen.getByText('Enter your email address.')).toBeDefined();
    expect(screen.getByText('Enter your password.')).toBeDefined();
    expect(server.to('POST /auth/login')).toEqual([]);
});

test('a wrong password and too many attempts are explained, and what was typed stays', async () => {
    const { server, user } = await open({
        'GET /auth/me': signedOut, 'POST /auth/login': refusal(401, 'BAD_CREDENTIALS'),
    });
    await signIn(user, 'pharmacy@medishield.example');
    await screen.findByText('The email address or the password is wrong.');
    expect(screen.queryByRole('dialog')).toBeNull();
    server.answers['POST /auth/login'] = refusal(429, 'TOO_MANY_ATTEMPTS', { 'Retry-After': '840' });
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    await screen.findByText(/Try again in 14 minutes\./);
    expect(screen.getByLabelText('Email address')).toHaveProperty('value', 'pharmacy@medishield.example');
});

test('two quick clicks sign in once', async () => {
    const answer = later<Answer>();
    const { server, user } = await open({ 'GET /auth/me': signedOut, 'POST /auth/login': () => answer.promise });
    await user.type(await screen.findByLabelText('Email address'), 'a@b.example');
    await user.type(screen.getByLabelText('Password'), 'x{Enter}{Enter}');
    expect(server.to('POST /auth/login')).toHaveLength(1);
    await act(async () => answer.settle(pharmacy));
    await screen.findByText('packs of first');
});

test('a server that does not answer at the start is no sign-out, and can be asked again', async () => {
    const { server, user } = await open({ 'GET /auth/me': noConnection });
    await screen.findByText(/server did not answer/);
    expect(screen.queryByLabelText('Password')).toBeNull();
    server.answers['GET /auth/me'] = pharmacy;
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    await screen.findByText('packs of first');
});

test('when the session ends, a window opens over the page and nothing on the page is lost', async () => {
    const { server, user } = await openSignedIn({ 'POST /auth/login': pharmacy });
    await user.type(screen.getByLabelText('Note'), 'half a sentence');
    const page = screen.getByRole('heading', { name: 'Test stock' });
    server.answers['GET /units'] = signedOut;
    await user.click(screen.getByRole('button', { name: 'Refresh' }));

    const window = await signInWindow();
    expect(within(window).getByLabelText('Email address')).toHaveProperty('value', 'pharmacy@medishield.example');
    expect(screen.getByLabelText('Note')).toHaveProperty('value', 'half a sentence');

    server.answers['GET /units'] = { status: 200, json: { owner: 'first, read again' } };
    await user.type(within(window).getByLabelText('Password'), 'a password{Enter}');
    await noWindow();
    // The page's data is read again, and the page itself was never replaced.
    await screen.findByText('packs of first, read again');
    expect(screen.getByRole('heading', { name: 'Test stock' })).toBe(page);
    expect(screen.getByLabelText('Note')).toHaveProperty('value', 'half a sentence');
    expect(screen.getByText('labels 1')).toBeDefined();
    expect(mounted).toBe(1);
});

test('a write refused for an ended session is sent again only by the user, with the same key', async () => {
    const { server, user } = await openSignedIn({ 'POST /auth/login': pharmacy, 'POST /sales': signedOut });
    await user.click(screen.getByRole('button', { name: 'Sell' }));
    await user.type(within(await signInWindow()).getByLabelText('Password'), 'a password{Enter}');
    await noWindow();
    expect(server.to('POST /sales')).toHaveLength(1);

    server.answers['POST /sales'] = { status: 201, json: {} };
    await user.click(screen.getByRole('button', { name: 'Send again' }));
    await screen.findByText('Sold');
    const [first, second] = server.to('POST /sales').map(({ headers }) => headers);
    expect(second.get('Idempotency-Key')).toBe(first.get('Idempotency-Key'));
    expect(second.get('X-CSRF-Token')).toBe('token-id-PHARMACY');
});

test('the window cannot be closed without signing in', async () => {
    const { server, user } = await openSignedIn();
    server.answers['GET /units'] = signedOut;
    await user.click(screen.getByRole('button', { name: 'Refresh' }));
    const window = await signInWindow() as HTMLDialogElement;
    // Escape gives "cancel"; a second one makes some browsers close the window all the same.
    expect(window.dispatchEvent(new Event('cancel', { cancelable: true }))).toBe(false);
    window.close();
    await waitFor(() => expect(window.open).toBe(true));
});

test('another person in the window gets an empty cache and their own first page', async () => {
    const manufacturer = person('MANUFACTURER');
    const { server, client, user } = await openSignedIn({ 'POST /auth/login': manufacturer });
    // The first person's page would ask before it is left. That must not keep it on screen.
    await user.type(screen.getByLabelText('Note'), 'do not leave');
    server.answers['GET /units'] = signedOut;
    await user.click(screen.getByRole('button', { name: 'Refresh' }));
    await signInWindow();
    await signIn(user, 'manufacturer@medishield.example');

    await screen.findByRole('heading', { name: 'Medicines' });
    expect(window.location.pathname).toBe('/medicines');
    expect(screen.queryByText(/packs of/)).toBeNull();
    // Only what the new person's own page has read.
    expect(client.getQueryCache().getAll().map(({ queryKey }) => queryKey[0])).toEqual(['/medicines']);
    expect(screen.getByText('manufacturer@medishield.example')).toBeDefined();
    expect(mounted).toBe(0);
});

test('another person of the same role does not see the first one\'s page either', async () => {
    const other = person('PHARMACY', { id: 'other', email: 'other@medishield.example' });
    const { server, user } = await openSignedIn({ 'POST /auth/login': other });
    await user.type(screen.getByLabelText('Note'), 'private');
    server.answers['GET /units'] = signedOut;
    await user.click(screen.getByRole('button', { name: 'Refresh' }));
    await signInWindow();
    server.answers['GET /units'] = { status: 200, json: { owner: 'second' } };
    await signIn(user, 'other@medishield.example');
    await screen.findByText('packs of second');
    expect(screen.getByLabelText('Note')).toHaveProperty('value', '');
});

test('after a sign-in in another tab the token is read again, and the user sends the write again', async () => {
    const { server, user } = await openSignedIn({ 'POST /sales': refusal(403, 'CSRF_FAILED') });
    await user.type(screen.getByLabelText('Note'), 'kept');
    server.answers['GET /auth/me'] = { status: 200, json: { ...pharmacy.json, csrfToken: 'token of the other tab' } };
    await user.click(screen.getByRole('button', { name: 'Sell' }));
    await waitFor(() => expect(server.to('GET /auth/me')).toHaveLength(2));
    expect(server.to('POST /sales')).toHaveLength(1);

    server.answers['POST /sales'] = { status: 201, json: {} };
    await user.click(screen.getByRole('button', { name: 'Send again' }));
    await screen.findByText('Sold');
    expect(server.to('POST /sales')[1].headers.get('X-CSRF-Token')).toBe('token of the other tab');
    expect(screen.getByLabelText('Note')).toHaveProperty('value', 'kept');
    expect(mounted).toBe(1);
});

test('if another person signed in in the other tab, this tab becomes theirs', async () => {
    const { server, user } = await openSignedIn({ 'POST /sales': refusal(403, 'CSRF_FAILED') });
    server.answers['GET /auth/me'] = distributor;
    server.answers['GET /units'] = { status: 200, json: { owner: 'distributor' } };
    await user.click(screen.getByRole('button', { name: 'Sell' }));
    await screen.findByText('distributor@medishield.example');
    await screen.findByText('packs of distributor');
    expect(server.to('POST /sales')).toHaveLength(1);
});

test('signing out clears the data and shows the sign-in page', async () => {
    const { server, client, user } = await openSignedIn();
    await user.click(screen.getByRole('button', { name: 'Sign out' }));
    await screen.findByLabelText('Password');
    expect(server.to('POST /auth/logout')[0].headers.get('X-CSRF-Token')).toBe('token-id-PHARMACY');
    expect(client.getQueryCache().getAll()).toEqual([]);
    expect(screen.queryByText(/packs of/)).toBeNull();
    expect(screen.queryByText(/did not confirm/)).toBeNull();
    // The next person must not land on the page of this one.
    await waitFor(() => expect(window.location.pathname).toBe('/'));
});

test('signing out clears the data even when the request fails, and says that the server did not confirm it', async () => {
    const { client, user } = await openSignedIn({ 'POST /auth/logout': noConnection });
    await user.click(screen.getByRole('button', { name: 'Sign out' }));
    await screen.findByText(/did not confirm/);
    expect(screen.getByLabelText('Password')).toBeDefined();
    expect(client.getQueryCache().getAll()).toEqual([]);
});

test('signing out does not wait for a slow server, and needs no session', async () => {
    const answer = later<Answer>();
    const { user } = await openSignedIn({ 'POST /auth/logout': () => answer.promise });
    await user.click(screen.getByRole('button', { name: 'Sign out' }));
    await screen.findByLabelText('Password');
    // The session had ended already, which is as good as signed out.
    await act(async () => answer.settle(signedOut));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.queryByText(/did not confirm/)).toBeNull();
});

test('a page that warns before it is left also stops the sign-out', async () => {
    const { server, user } = await openSignedIn();
    await user.type(screen.getByLabelText('Note'), 'do not leave');
    await user.click(screen.getByRole('button', { name: 'Sign out' }));
    expect(screen.getByLabelText('Note')).toHaveProperty('value', 'do not leave');
    expect(server.to('POST /auth/logout')).toEqual([]);
});

test('signing in at the address /sign-out does not sign out again', async () => {
    const { server, user } = await open({ 'GET /auth/me': signedOut, 'POST /auth/login': pharmacy }, '/sign-out');
    await signIn(user, 'pharmacy@medishield.example');
    await screen.findByText('packs of first');
    expect(server.to('POST /auth/logout')).toEqual([]);
});

test('coming back to the tab takes over the token of the same person and leaves the page alone', async () => {
    const answer = later<Answer>();
    const { server, user } = await openSignedIn({ 'POST /sales': () => answer.promise });
    await user.type(screen.getByLabelText('Note'), 'kept');
    await user.click(screen.getByRole('button', { name: 'Sell' }));
    server.answers['GET /auth/me'] = { status: 200, json: { ...pharmacy.json, csrfToken: 'newer token' } };
    await comeBack();
    expect(server.to('GET /auth/me')).toHaveLength(2);
    // Nothing on the page is read again, and the write in flight is neither lost nor repeated.
    expect(server.to('GET /units')).toHaveLength(1);
    await act(async () => answer.settle({ status: 201, json: {} }));
    await screen.findByText('Sold');
    expect(server.to('POST /sales')).toHaveLength(1);
    expect(screen.getByLabelText('Note')).toHaveProperty('value', 'kept');
    expect(mounted).toBe(1);

    await user.click(screen.getByRole('button', { name: 'Sell' }));
    expect(server.to('POST /sales')[1].headers.get('X-CSRF-Token')).toBe('newer token');
});

test('a write that is refused while the token is taken over can be sent again', async () => {
    const answer = later<Answer>();
    const { server, user } = await openSignedIn({ 'POST /sales': () => answer.promise });
    await user.click(screen.getByRole('button', { name: 'Sell' }));
    server.answers['GET /auth/me'] = { status: 200, json: { ...pharmacy.json, csrfToken: 'newer token' } };
    await comeBack();
    await act(async () => answer.settle(refusal(403, 'CSRF_FAILED')));
    server.answers['POST /sales'] = { status: 201, json: {} };
    await user.click(screen.getByRole('button', { name: 'Send again' }));
    await screen.findByText('Sold');
    const [first, second] = server.to('POST /sales').map(({ headers }) => headers);
    expect(second.get('X-CSRF-Token')).toBe('newer token');
    expect(second.get('Idempotency-Key')).toBe(first.get('Idempotency-Key'));
});

test('coming back after another person signed in elsewhere clears everything of the first', async () => {
    const { server, client, user } = await openSignedIn();
    await user.type(screen.getByLabelText('Note'), 'do not leave');
    server.answers['GET /auth/me'] = person('MANUFACTURER');
    await comeBack();
    await screen.findByRole('heading', { name: 'Medicines' });
    // Only what the new person's own page has read.
    expect(client.getQueryCache().getAll().map(({ queryKey }) => queryKey[0])).toEqual(['/medicines']);
    expect(mounted).toBe(0);
});

test('coming back to an ended session opens the window, and coming back again leaves the window alone', async () => {
    const { server, user } = await openSignedIn();
    server.answers['GET /auth/me'] = signedOut;
    await comeBack();
    const window = await signInWindow();
    const password = within(window).getByLabelText('Password');
    await user.type(password, 'half a pass');
    await comeBack();
    expect(server.to('GET /auth/me')).toHaveLength(3);
    expect(await signInWindow()).toBe(window);
    expect(password).toHaveProperty('value', 'half a pass');
    expect(document.activeElement).toBe(password);
    expect(mounted).toBe(1);
});

async function openEnded(answers: Parameters<typeof fakeApi>[0] = {}) {
    const all = await openSignedIn(answers);
    await all.user.type(screen.getByLabelText('Note'), 'do not leave');
    all.server.answers['GET /auth/me'] = signedOut;
    all.server.answers['GET /units'] = signedOut;
    await comeBack();
    await signInWindow();
    return all;
}
// What a browser tells a tab that is shown again.
const showTab = () => act(async () => {
    document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
    window.dispatchEvent(new Event('focus'));
});

test('another person signs in elsewhere while the window is open: the page of the first is cleared', async () => {
    const { server, client } = await openEnded();
    server.answers['GET /auth/me'] = person('MANUFACTURER');
    server.answers['GET /units'] = { status: 200, json: { owner: 'second' } };
    await showTab();
    await screen.findByRole('heading', { name: 'Medicines' });
    expect(screen.getByText('manufacturer@medishield.example')).toBeDefined();
    expect(screen.queryByRole('dialog')).toBeNull();
    // Only what the new person's own page has read.
    expect(client.getQueryCache().getAll().map(({ queryKey }) => queryKey[0])).toEqual(['/medicines']);
    expect(mounted).toBe(0);
});

test('the same person signs in elsewhere while the window is open: it closes and the page stays', async () => {
    const { server, user } = await openEnded({ 'POST /sales': { status: 201, json: {} } });
    server.answers['GET /auth/me'] = { status: 200, json: { ...pharmacy.json, csrfToken: 'newer token' } };
    server.answers['GET /units'] = { status: 200, json: { owner: 'first, read again' } };
    await showTab();
    await noWindow();
    await screen.findByText('packs of first, read again');
    expect(screen.getByLabelText('Note')).toHaveProperty('value', 'do not leave');
    expect(screen.getByText('labels 1')).toBeDefined();
    expect(mounted).toBe(1);
    await user.click(screen.getByRole('button', { name: 'Sell' }));
    expect(server.to('POST /sales')[0].headers.get('X-CSRF-Token')).toBe('newer token');
});

test.each([['open', openEnded], ['closed', openSignedIn]])(
    'with the window %s, the page reads nothing again before it is known who is signed in', async (_, start) => {
        const answer = later<Answer>();
        const { server } = await start();
        const before = server.to('GET /units').length;
        server.answers['GET /auth/me'] = () => answer.promise;
        server.answers['GET /units'] = { status: 200, json: { owner: 'second' } };
        await showTab();
        expect(server.to('GET /units')).toHaveLength(before);
        expect(screen.queryByText('packs of second')).toBeNull();
        await act(async () => answer.settle(person('MANUFACTURER')));
        await screen.findByRole('heading', { name: 'Medicines' });
        expect(server.to('GET /units')).toHaveLength(before);
    });

test('a tab that is shown again reads its page again for the same person', async () => {
    const { server } = await openSignedIn();
    server.answers['GET /units'] = { status: 200, json: { owner: 'first, read again' } };
    await showTab();
    await screen.findByText('packs of first, read again');
    expect(server.to('GET /auth/me')).toHaveLength(2);
    expect(server.to('GET /units')).toHaveLength(2);
});

test('a sign-in that is being sent decides, not what was asked at the same time', async () => {
    const [asked, sent] = [later<Answer>(), later<Answer>()];
    const { server, user } = await openEnded({ 'POST /auth/login': () => sent.promise });
    server.answers['GET /auth/me'] = () => asked.promise;
    await comeBack();
    await user.type(within(await signInWindow()).getByLabelText('Password'), 'a password{Enter}');
    // The other tab's person was signed in until this sign-in took their place.
    await act(async () => asked.settle(distributor));
    await comeBack();
    expect(server.to('GET /auth/me')).toHaveLength(3);
    expect(mounted).toBe(1);
    server.answers['GET /units'] = { status: 200, json: { owner: 'first, read again' } };
    await act(async () => sent.settle(pharmacy));
    await noWindow();
    await screen.findByText('packs of first, read again');
    expect(screen.getByLabelText('Note')).toHaveProperty('value', 'do not leave');
    expect(mounted).toBe(1);
});

test('after a sign-in that failed, it is asked again who is signed in', async () => {
    const { server, user } = await openEnded({ 'POST /auth/login': refusal(401, 'BAD_CREDENTIALS') });
    const password = within(await signInWindow()).getByLabelText('Password');
    await user.type(password, 'wrong{Enter}');
    await screen.findByText('The email address or the password is wrong.');
    expect(password).toHaveProperty('value', 'wrong');
    server.answers['GET /auth/me'] = distributor;
    server.answers['GET /units'] = { status: 200, json: { owner: 'distributor' } };
    await user.type(password, '{Enter}');
    await screen.findByText('distributor@medishield.example');
    await screen.findByText('packs of distributor');
    expect(screen.queryByRole('dialog')).toBeNull();
});

test('coming back asks once at a time, and an unclear answer changes nothing', async () => {
    const answer = later<Answer>();
    const { server } = await openSignedIn();
    server.answers['GET /auth/me'] = () => answer.promise;
    await comeBack();
    await act(async () => void document.dispatchEvent(new Event('visibilitychange', { bubbles: true })));
    expect(server.to('GET /auth/me')).toHaveLength(2);
    await act(async () => answer.settle(refusal(503, 'DATABASE_UNAVAILABLE')));
    server.answers['GET /auth/me'] = noConnection;
    await act(async () => void document.dispatchEvent(new Event('visibilitychange', { bubbles: true })));
    expect(server.to('GET /auth/me')).toHaveLength(3);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByText('packs of first')).toBeDefined();
});

test('nobody is asked about when nobody is signed in', async () => {
    const { server } = await open({ 'GET /auth/me': signedOut });
    await screen.findByLabelText('Password');
    await comeBack();
    expect(server.to('GET /auth/me')).toHaveLength(1);
});
