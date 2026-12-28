import { act, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { StrictMode } from 'react';
import { beforeEach, expect, test, vi } from 'vitest';
import { fakeApi, later, noConnection, refusal } from '../test/fakeApi';
import { check, label, told } from './testing';
import { useCheck } from './useCheck';
import { VerifyApp } from './VerifyApp';

// The scanner has its own tests. This one finds a label when its button is pressed.
vi.mock('./Scanner', () => ({
    Scanner: ({ onLabel, onLeave }: { onLabel: (text: string) => void; onLeave: () => void }) => (
        <><h1 tabIndex={-1}>Scanner</h1><button onClick={() => onLabel(label())}>find</button><button onClick={onLeave}>leave</button></>
    ),
}));

const SCAN = 'POST /verify/scan';
const REDEEM = 'POST /verify/redeem';
type Answers = Parameters<typeof fakeApi>[0];

beforeEach(() => localStorage.clear());

function open(answers: Answers = {}, address = `/verify#${label()}`) {
    window.history.replaceState(null, '', address);
    const server = fakeApi({ [SCAN]: told('READY'), ...answers });
    // As in main.tsx: everything that starts by itself is started twice.
    render(<StrictMode><VerifyApp/></StrictMode>);
    return { server, user: userEvent.setup() };
}
const heading = (name: string | RegExp) => screen.findByRole('heading', { level: 1, name });
const field = () => screen.findByLabelText<HTMLInputElement>('Scratch code');
const press = (name: string) => screen.getByRole('button', { name });
async function enter(user: ReturnType<typeof userEvent.setup>, code = 'ABCDE-FGHJK') {
    await user.type(await field(), code);
    await user.click(press('Check this pack'));
}
const keyOf = (call: { headers: Headers }) => call.headers.get('Idempotency-Key');

test('without a label the page starts with one button and sends nothing', async () => {
    const { server, user } = open({}, '/verify');
    await heading('Check a medicine pack');
    expect(screen.getAllByRole('button').map(({ textContent }) => textContent)).toEqual(['Scan QR code']);
    expect(server.calls).toEqual([]);
    await user.click(press('Scan QR code'));
    await user.click(press('find'));
    await heading('Enter the scratch code');
    expect(server.to(SCAN)).toHaveLength(1);
});

test('the label of the address is sent once, with a stored device secret and nothing of the staff pages', async () => {
    const { server } = open();
    await heading('Enter the scratch code');
    expect(server.calls).toHaveLength(1);
    const [{ body, headers }] = server.to(SCAN);
    expect(body).toEqual({ label: label(), device: localStorage.getItem('medishield-device') });
    expect([...headers.keys()]).toEqual(['content-type']);
    expect(screen.getByText('Demo Paracetamol')).toBeDefined();
});

test('the label leaves the address, and is never shown', async () => {
    open();
    await heading('Enter the scratch code');
    expect(window.location.href).toMatch(/\/verify$/);
    expect(document.documentElement.innerHTML).not.toContain(label());
});

test('an address with a damaged label says so and sends nothing', async () => {
    const { server } = open({}, '/verify#half-a-label');
    await heading('Check a medicine pack');
    expect(screen.getByRole('status').textContent).toMatch(/no complete label/);
    expect(server.calls).toEqual([]);
    expect(window.location.hash).toBe('');
});

test('a new label in the address of the open page starts a new check, without the old code', async () => {
    const { server, user } = open();
    await user.type(await field(), 'ABCDE');
    act(() => {
        window.location.hash = label(2);
    });
    await waitFor(() => expect(server.to(SCAN)).toHaveLength(2));
    expect(server.to(SCAN)[1].body).toMatchObject({ label: label(2) });
    expect((await field()).value).toBe('');
    expect(window.location.hash).toBe('');
});

test('a late answer about an earlier label is ignored', async () => {
    const first = later<ReturnType<typeof told>>();
    const { server } = open({ [SCAN]: call => (call.body as { label: string }).label === label() ? first.promise : told('NOT_REGISTERED', { pack: null }) });
    await heading('Checking the label');
    act(() => {
        window.location.hash = label(2);
    });
    await heading('Not registered');
    await act(async () => first.settle(told('READY')));
    await heading('Not registered');
    expect(server.calls).toHaveLength(2);
});

test('the back button leads from the scanner and from a check to the start, without the code', async () => {
    const { user } = open({}, '/verify');
    await user.click(press('Scan QR code'));
    act(() => window.history.back());
    await heading('Check a medicine pack');
    await user.click(press('Scan QR code'));
    await user.click(press('find'));
    await user.type(await field(), 'ABCDE');
    act(() => window.history.back());
    await heading('Check a medicine pack');
    await user.click(press('Scan QR code'));
    await user.click(press('find'));
    expect((await field()).value).toBe('');
});

test('the page\'s own way back does the same', async () => {
    const { user } = open({}, '/verify');
    await user.click(press('Scan QR code'));
    await user.click(press('leave'));
    await heading('Check a medicine pack');
});

test('after a reload during a check, scanning adds no second step back', async () => {
    const { user } = open({}, '/verify');
    // What the browser keeps of the entry that was open.
    window.history.replaceState({ inCheck: true }, '');
    const added = vi.spyOn(window.history, 'pushState');
    await user.click(press('Scan QR code'));
    expect(added).not.toHaveBeenCalled();
});

test('no cookie of a member of staff goes along', async () => {
    const { user } = open({ [REDEEM]: told('PASSED') });
    const sent = vi.spyOn(window, 'fetch');
    await enter(user);
    await heading('Registered pack: checks passed');
    expect(sent.mock.calls.map(([, init]) => init?.credentials)).toEqual(['omit']);
});

test.each(['abcde fghjk', 'ABCDE-FGHJK', ' AbCdEfGhJk '])('%j is sent as the same code', async typed => {
    const { server, user } = open({ [REDEEM]: told('PASSED') });
    await enter(user, typed);
    await heading('Registered pack: checks passed');
    const [{ body, headers }] = server.to(REDEEM);
    expect(body).toEqual({ label: label(), device: localStorage.getItem('medishield-device'), code: 'ABCDEFGHJK' });
    expect(headers.get('Idempotency-Key')).toMatch(/^[0-9a-f-]{36}$/);
});

test.each([
    ['ABCDE-FGH0i', /“0” and “I”/], ['ABCDE-FGHJ?', /“\?”/], ['ABCDE-FGHJ', /10 letters and numbers.*You entered 9/], ['ABCDE-FGHJKL', /You entered 11/], ['', /Enter the code/],
])('%j is not sent, and the field says why', async (typed, words) => {
    const { server, user } = open();
    const input = await field();
    if (typed) {
        await user.type(input, typed);
    }
    await user.click(press('Check this pack'));
    const message = document.getElementById(input.getAttribute('aria-describedby')!.split(' ').at(-1)!)!;
    expect(message.textContent).toMatch(words);
    expect(input.getAttribute('aria-invalid')).toBe('true');
    expect(document.activeElement).toBe(input);
    expect(server.to(REDEEM)).toEqual([]);
    await user.type(input, 'A');
    expect(input.getAttribute('aria-invalid')).toBeNull();
});

test('the browser is asked neither to remember nor to correct the code', async () => {
    open();
    const input = await field();
    expect([input.autocomplete, input.getAttribute('autocapitalize'), input.getAttribute('spellcheck'), input.name]).toEqual(['off', 'characters', 'false', '']);
});

test('a double click sends one request', async () => {
    const answer = later<ReturnType<typeof told>>();
    const { server, user } = open({ [REDEEM]: () => answer.promise });
    await user.type(await field(), 'ABCDEFGHJK');
    await user.dblClick(press('Check this pack'));
    expect(screen.getByRole('button', { name: 'Checking' }).getAttribute('aria-disabled')).toBe('true');
    await user.click(press('Checking'));
    await act(async () => answer.settle(told('PASSED')));
    await heading('Registered pack: checks passed');
    expect(server.to(REDEEM)).toHaveLength(1);
});

test.each([['no connection', noConnection], ['an answer that is no JSON', { status: 502, text: '<html>' }], ['a success that is no result', { status: 200, json: {} }],
    ['an unknown result', { status: 200, json: { ...check('PASSED'), result: 'SOMETHING_NEW' } }], ['a result of the label alone', { status: 200, json: check('READY') }],
    ['a pass that says nothing of the expiry', { status: 200, json: { ...check('PASSED'), expired: undefined } }],
    ['a pass that says nothing of a recall', { status: 200, json: { ...check('PASSED'), recallRequested: undefined } }],
    ['a pass that says nothing of unusual activity', { status: 200, json: { ...check('PASSED'), unusualActivity: undefined } }]] as const)(
    'a lost answer (%s) shows "Not confirmed yet", and "Ask again" repeats the key', async (_, lost) => {
        const { server, user } = open({ [REDEEM]: lost });
        await enter(user);
        await heading('Not confirmed yet');
        expect(screen.getByText(/did not get an answer/)).toBeDefined();
        expect(screen.getByText('Demo Paracetamol')).toBeDefined();
        server.answers[REDEEM] = told('WAITING');
        await user.click(press('Ask again'));
        await waitFor(() => expect(screen.queryByText(/did not get an answer/)).toBeNull());
        await heading('Not confirmed yet');
        server.answers[REDEEM] = told('PASSED');
        await user.click(press('Ask again'));
        await heading('Registered pack: checks passed');
        const keys = server.to(REDEEM).map(keyOf);
        expect(keys).toHaveLength(3);
        expect(new Set(keys).size).toBe(1);
    });

test.each([
    ['NOT_ON_LEDGER', refusal(409, 'NOT_ON_LEDGER')], ['LEDGER_UNAVAILABLE', refusal(503, 'LEDGER_UNAVAILABLE')], ['CONFLICT', refusal(409, 'CONFLICT')],
    ['WRONG_CODE', told('WRONG_CODE')], ['NO_SALE', told('NO_SALE')],
])('after %s the same code goes with a new key', async (_, first) => {
    const { server, user } = open({ [REDEEM]: told('WAITING') });
    await enter(user);
    await heading('Not confirmed yet');
    server.answers[REDEEM] = first;
    await user.click(press('Ask again'));
    await waitFor(() => expect(screen.queryByText('Not confirmed yet')).toBeNull());
    server.answers[REDEEM] = told('PASSED');
    const again = screen.queryByRole('button', { name: 'Enter the code again' });
    if (again) {
        await user.click(again);
    }
    // What was typed is still there, to be compared or sent again.
    await user.click(screen.getByRole('button', { name: /^Check (this pack|again)$/ }));
    await heading('Registered pack: checks passed');
    const [one, two, three] = server.to(REDEEM).map(keyOf);
    expect(two).toBe(one);
    expect(three).not.toBe(one);
});

test('another code or another label never goes with an earlier key', async () => {
    const { server, user } = open({ [REDEEM]: noConnection });
    await enter(user);
    await heading('Not confirmed yet');
    act(() => {
        window.location.hash = label(2);
    });
    await enter(user);
    await heading('Not confirmed yet');
    const [one, two] = server.to(REDEEM);
    expect(keyOf(one)).not.toBe(keyOf(two));
    expect(two.body).toMatchObject({ label: label(2) });
});

test.each([[429, 'TOO_MANY_REQUESTS'], [503, 'LEDGER_UNAVAILABLE'], [503, 'DATABASE_UNAVAILABLE'], [500, 'WRONG_PEPPER'], [403, 'ORG_NOT_APPROVED']])(
    '%i %s is told to a buyer in plain words, for the label and for the code', async (status, code) => {
        const { server, user } = open({ [SCAN]: refusal(status, code), [REDEEM]: refusal(status, code) });
        await heading('The check did not work');
        const words = status === 429 || status === 503 ? /in a moment/ : /could not be finished/;
        const plain = (text: string) => {
            expect(text).toMatch(words);
            expect(text).toMatch(/says nothing about the medicine/);
            expect(text).not.toMatch(/operator|administrator|server's words|sign in|session|[A-Z]_[A-Z]/i);
        };
        plain(document.body.textContent!);
        server.answers[SCAN] = told('READY');
        await user.click(press('Try again'));
        await enter(user);
        plain((await screen.findByRole('alert')).textContent!);
        expect((await field()).value).toBe('ABCDE-FGHJK');
        // Still where the buyer pressed, so that pressing again is easy.
        expect(document.activeElement).toBe(press('Check this pack'));
    });

test('an answer to a label may leave out unusual activity, and one to a code brings it', async () => {
    const { user } = open({ [SCAN]: { status: 200, json: { ...check('READY'), unusualActivity: undefined } }, [REDEEM]: told('PASSED', { unusualActivity: true }) });
    await enter(user);
    await heading('Unusual activity was seen for this pack');
    expect(screen.getByRole('heading', { level: 2, name: 'Registered pack: checks passed' })).toBeDefined();
});

test('no answer about the label names the connection', async () => {
    const { server, user } = open({ [SCAN]: noConnection });
    await heading('The check did not work');
    expect(document.body.textContent).toMatch(/connection/);
    server.answers[SCAN] = told('RECALLED');
    await user.click(press('Try again'));
    await heading('Recalled: do not use');
});

test.each(['PASSED', 'ALREADY_CHECKED', 'ALREADY_USED', 'WAITING', 'NO_SALE', 'WRONG_CODE', 'TRY_LATER'] as const)('%s is no answer to a label', async result => {
    open({ [SCAN]: { status: 200, json: check(result) } });
    await heading('The check did not work');
});

// As the browser does it: an aborted request fails, and so does the reading of its body.
const never = (signal: AbortSignal) => new Promise<never>((_, fail) => signal.addEventListener('abort', () => fail(signal.reason)));
const SILENT: [string, (signal: AbortSignal) => Promise<Response>][] = [
    ['a request that is never answered', never],
    ['an answer that never ends', async signal => new Response(new ReadableStream({
        start: body => {
            body.enqueue(new TextEncoder().encode('{"result":'));
            signal.addEventListener('abort', () => body.error(signal.reason));
        },
    }))],
];

test.each(SILENT)('%s ends after 30 seconds for a label and 60 for a code', async (_, silent) => {
    vi.useFakeTimers();
    try {
        const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
        const title = () => screen.getByRole('heading', { level: 1 }).textContent;
        const { server } = open();
        const answered = window.fetch;
        const keys: (string | null)[] = [];
        const silence = async (_url: unknown, init?: RequestInit) => {
            keys.push(new Headers(init!.headers).get('Idempotency-Key'));
            return silent(init!.signal!);
        };
        await pass(0);
        expect(title()).toBe('Enter the scratch code');

        vi.stubGlobal('fetch', silence);
        act(() => {
            window.location.hash = label(2);
        });
        await pass(29_000);
        expect(title()).toBe('Checking the label');
        await pass(1_100);
        expect(title()).toBe('The check did not work');

        vi.stubGlobal('fetch', answered);
        fireEvent.click(press('Try again'));
        await pass(0);
        fireEvent.change(screen.getByLabelText('Scratch code'), { target: { value: 'ABCDEFGHJK' } });
        vi.stubGlobal('fetch', silence);
        fireEvent.click(press('Check this pack'));
        await pass(59_000);
        expect(title()).toBe('Enter the scratch code');
        await pass(1_100);
        expect(title()).toBe('Not confirmed yet');

        vi.stubGlobal('fetch', answered);
        server.answers[REDEEM] = told('PASSED');
        fireEvent.click(press('Ask again'));
        await pass(0);
        expect(title()).toBe('Registered pack: checks passed');
        expect(keyOf(server.to(REDEEM)[0])).toBe(keys.at(-1));
    } finally {
        vi.useRealTimers();
    }
});

test('a late result is not shown for the pack that was scanned meanwhile', async () => {
    const answer = later<ReturnType<typeof told>>();
    const { server, user } = open({ [REDEEM]: () => answer.promise });
    await enter(user);
    act(() => {
        window.location.hash = label(2);
    });
    await waitFor(() => expect(server.to(SCAN)).toHaveLength(2));
    await waitFor(async () => expect((await field()).value).toBe(''));
    await act(async () => answer.settle(told('PASSED')));
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Enter the scratch code');
    expect(screen.queryByText('Registered pack: checks passed')).toBeNull();
});

test('a late result does not come up after the buyer went back', async () => {
    const answer = later<ReturnType<typeof told>>();
    const { user } = open({ [REDEEM]: () => answer.promise }, '/verify');
    await user.click(press('Scan QR code'));
    await user.click(press('find'));
    await enter(user);
    act(() => window.history.back());
    await heading('Check a medicine pack');
    await act(async () => answer.settle(told('PASSED')));
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Check a medicine pack');
});

test('a remark that is new with the answer to the code stays when the code is entered again', async () => {
    const { user } = open({ [REDEEM]: told('WRONG_CODE', { recallRequested: true }) });
    await enter(user);
    await user.click(await screen.findByRole('button', { name: 'Enter the code again' }));
    await heading('Enter the scratch code');
    expect(screen.getByText('A recall of this batch is being examined')).toBeDefined();
});

// Nothing on the screen shows it any more, so this looks at what is held.
test.each([['PASSED', ''], ['ALREADY_USED', ''], ['RECALLED', ''], ['TRY_LATER', ''], ['WRONG_CODE', 'ABCDEFGHJK'], ['WAITING', 'ABCDEFGHJK']] as const)(
    'after %s the code held is %j', async (result, left) => {
        fakeApi({ [SCAN]: told('READY'), [REDEEM]: told(result) });
        const { result: held } = renderHook(useCheck);
        await act(async () => held.current.begin(label()));
        act(() => held.current.setCode('ABCDEFGHJK'));
        await act(() => held.current.sendCode());
        expect(held.current.screen).toMatchObject({ at: 'result', check: { result } });
        expect(held.current.code).toBe(left);
    });

test('a mistake is read out once: as an alert, or with the field when the focus moves there', async () => {
    const { user } = open();
    await user.type(await field(), 'ABC{Enter}');
    expect(screen.getByRole('alert').textContent).toMatch(/You entered 3/);
    await user.type(await field(), 'D');
    expect(screen.queryByRole('alert')).toBeNull();
    // The field has its description before it gets the focus.
    let described: string | null = null;
    (await field()).addEventListener('focus', event => {
        described = (event.target as HTMLElement).getAttribute('aria-describedby');
    });
    press('Check this pack').focus();
    await user.keyboard('{Enter}');
    expect(document.activeElement).toBe(await field());
    expect(described).toMatch(/mistake/);
    expect(screen.getByText(/You entered 4/)).toBeDefined();
    expect(screen.queryByRole('alert')).toBeNull();
});

test('a code that the server finds malformed is told as such', async () => {
    const { user } = open({ [REDEEM]: refusal(422, 'INVALID_INPUT') });
    await enter(user);
    expect((await screen.findByRole('alert')).textContent).toMatch(/10 letters and numbers/);
});

test.each(['NOT_REGISTERED', 'RECORD_MISMATCH', 'RECALLED'] as const)('%s ends the check before a code is asked for', async result => {
    open({ [SCAN]: told(result) });
    await screen.findByText(/This check is about the label/);
    expect(screen.queryByLabelText('Scratch code')).toBeNull();
});

test.each(['RECALLED', 'TRY_LATER', 'ALREADY_CHECKED', 'ALREADY_USED', 'PASSED'] as const)('after %s only another pack can be checked', async result => {
    const { user } = open({ [REDEEM]: told(result) });
    await enter(user);
    await screen.findByText(/This check is about the label/);
    expect(screen.getAllByRole('button').map(({ textContent }) => textContent)).toEqual(['Check another pack']);
    await user.click(press('Check another pack'));
    await heading('Check a medicine pack');
});

test('the code is in no address and no storage', async () => {
    const { user } = open({ [REDEEM]: told('PASSED') });
    await enter(user);
    await heading('Registered pack: checks passed');
    const kept = JSON.stringify([{ ...localStorage }, { ...sessionStorage }, window.history.state, window.location.href, document.documentElement.innerHTML]);
    expect(kept).not.toMatch(/ABCDE/);
    expect(Object.keys(localStorage)).toEqual(['medishield-device']);
});

test('a browser that stores nothing says before the code is used that it cannot know this device later', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
        throw new DOMException('refused', 'QuotaExceededError');
    });
    const { server, user } = open({ [REDEEM]: told('PASSED') });
    await field();
    expect(screen.getByText(/cannot remember this check/)).toBeDefined();
    await enter(user);
    await heading('Registered pack: checks passed');
    const [scan] = server.to(SCAN);
    const [redeem] = server.to(REDEEM);
    expect((redeem.body as { device: string }).device).toBe((scan.body as { device: string }).device);
});

test('a browser that stores the secret does not frighten anybody', async () => {
    open();
    await field();
    expect(screen.queryByText(/cannot remember this check/)).toBeNull();
});

test('expiry and an open recall request are told before the code is entered', async () => {
    open({ [SCAN]: { status: 200, json: check('READY', { expired: true, recallRequested: true }) } });
    await field();
    expect(screen.getByText('Expired')).toBeDefined();
    expect(screen.getByText('A recall of this batch is being examined')).toBeDefined();
});

test('the focus moves to the heading of each new screen, and the tab is named after it', async () => {
    const { user } = open({ [REDEEM]: told('WRONG_CODE') }, '/verify');
    expect(document.activeElement).toBe(document.body);
    const isAt = async (name: string) => {
        const title = await heading(name);
        await waitFor(() => expect(document.activeElement).toBe(title));
        expect(document.title).toBe(`${name} - MediShield`);
    };
    await user.click(press('Scan QR code'));
    await waitFor(() => expect(document.activeElement?.textContent).toBe('Scanner'));
    await user.click(press('find'));
    await isAt('Enter the scratch code');
    await enter(user);
    await isAt('Scratch code does not match');
    await user.click(press('Enter the code again'));
    await isAt('Enter the scratch code');
});
