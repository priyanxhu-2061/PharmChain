import { act, renderHook } from '@testing-library/react';
import { expect, test } from 'vitest';
import { type Answer, fakeApi, later, noConnection, refusal, signedOut } from '../test/fakeApi';
import { api } from './client';
import { useWrite } from './useWrite';

const DONE = { status: 201, json: { id: 1 } };

function start(first: Answer | (() => Answer | Promise<Answer>), options?: Parameters<typeof useWrite>[1]) {
    const server = fakeApi({ 'POST /sales': first });
    const { result, rerender } = renderHook(
        ({ code }) => useWrite<{ id: number }>(key => api('POST', '/sales', { body: { code }, key }), options),
        { initialProps: { code: 'A' } },
    );
    return {
        result,
        // As a form does: the content is on screen, then the button is pressed.
        async send(code = 'A') {
            rerender({ code });
            await act(async () => result.current.submit({ code }));
        },
        retry: () => act(async () => result.current.retry()),
        type: (code: string) => rerender({ code }),
        next(answer: Answer | (() => Answer)) {
            server.answers['POST /sales'] = answer;
        },
        keys: () => server.calls.map(({ headers }) => headers.get('Idempotency-Key')),
        bodies: () => server.calls.map(({ body }) => (body as { code: string }).code),
    };
}

test('two quick submits make one request', async () => {
    const answer = later<Answer>();
    const form = start(() => answer.promise);
    act(() => {
        form.result.current.submit({ code: 'A' });
        form.result.current.submit({ code: 'A' });
        form.result.current.retry();
    });
    expect(form.result.current.state).toBe('sending');
    await act(async () => answer.settle(DONE));
    expect(form.keys()).toHaveLength(1);
    expect(form.result.current).toMatchObject({ state: 'committed', data: { id: 1 } });
});

test('202 is pending, and the same content keeps its key', async () => {
    const form = start({ status: 202, json: { id: 1 } });
    await form.send();
    expect(form.result.current).toMatchObject({ state: 'pending', data: { id: 1 } });
    await form.send();
    const [first, second] = form.keys();
    expect(second).toBe(first);
});

test('a write that is done gets a new key next time', async () => {
    const form = start(DONE);
    await form.send();
    await form.send();
    const [first, second] = form.keys();
    expect(first).toMatch(/^[0-9a-f-]{36}$/);
    expect(second).not.toBe(first);
});

test.each([
    ['no connection', noConnection as () => Answer],
    ['a 5xx answer', refusal(500, 'INTERNAL')],
    ['a lost database', refusal(503, 'DATABASE_UNAVAILABLE')],
    ['an answer of nginx', { status: 502, text: '<html>' }],
    ['a record that an operator must check', refusal(500, 'OPERATOR_CHECK_NEEDED')],
    ['a write that the ledger may hold by now', refusal(409, 'NOT_ON_LEDGER')],
])('%s is unknown: the same content keeps its key, changed content does not', async (_, answer) => {
    const form = start(answer);
    await form.send('A');
    expect(form.result.current.state).toBe('unknown');
    await form.retry();
    await form.send('A');
    await form.send('B');
    const [first, second, third, changed] = form.keys();
    expect([second, third]).toEqual([first, first]);
    expect(changed).not.toBe(first);
});

test('a retry repeats what was sent, not what has been typed since', async () => {
    const form = start(noConnection as () => Answer);
    await form.send('A');
    form.type('B');
    form.next(DONE);
    await form.retry();
    expect(form.bodies()).toEqual(['A', 'A']);
    expect(form.result.current.state).toBe('committed');
});

test.each([
    ['a conflict', refusal(409, 'CONFLICT')],
    ['invalid input', refusal(400, 'INVALID_INPUT')],
    // The API records these two as failures: nothing was written, and the key is used up.
    ['a ledger that could not be reached', refusal(503, 'LEDGER_UNAVAILABLE')],
    ['a gateway that refused', refusal(502, 'GATEWAY_ERROR')],
])('%s is refused and gets a new key next time', async (_, answer) => {
    const form = start(answer);
    await form.send();
    expect(form.result.current).toMatchObject({ state: 'refused', error: { code: (answer.json as { code: string }).code } });
    // Nothing is left to repeat.
    await form.retry();
    expect(form.keys()).toHaveLength(1);
    await form.send();
    const [first, second] = form.keys();
    expect(second).not.toBe(first);
});

test.each([['an ended session', signedOut], ['a changed session', refusal(403, 'CSRF_FAILED')]])(
    '%s refuses the write and keeps its key, and nothing is sent again by itself', async (_, answer) => {
        const form = start(answer);
        await form.send();
        expect(form.result.current.state).toBe('refused');
        expect(form.keys()).toHaveLength(1);
        form.next(DONE);
        await form.retry();
        const [first, second] = form.keys();
        expect(second).toBe(first);
        expect(form.result.current.state).toBe('committed');
    });

test('a session that ends after a lost answer leaves the outcome unknown', async () => {
    const form = start(noConnection as () => Answer);
    await form.send();
    form.next(signedOut);
    await form.retry();
    expect(form.result.current).toMatchObject({ state: 'unknown', error: { code: 'NOT_AUTHENTICATED' } });
    form.next(DONE);
    await form.retry();
    expect(new Set(form.keys()).size).toBe(1);
});

test('an unknown outcome keeps its key while other content is sent in between', async () => {
    const form = start(noConnection as () => Answer);
    await form.send('A');
    form.next(refusal(400, 'INVALID_INPUT'));
    await form.send('B');
    expect(form.result.current.state).toBe('refused');
    form.next(DONE);
    await form.send('A');
    const [first, other, again] = form.keys();
    expect(other).not.toBe(first);
    expect(again).toBe(first);
    // Settled now, so the same content is a new request.
    await form.send('A');
    expect(form.keys()[3]).not.toBe(first);
});

test('two unknown outcomes keep their own keys, and retry repeats the latest', async () => {
    const form = start(noConnection as () => Answer);
    await form.send('A');
    await form.send('B');
    await form.retry();
    await form.send('A');
    const [a, b, retried, again] = form.keys();
    expect([retried, again]).toEqual([b, a]);
    expect(form.bodies()).toEqual(['A', 'B', 'B', 'A']);
});

test('a value taken after a lost answer is most likely our own, but no longer once that attempt is done', async () => {
    const server = fakeApi({ 'POST /sales': noConnection });
    const { result } = renderHook(() => useWrite(() => api('POST', '/sales')));
    const send = () => act(async () => result.current.submit('A', 'A'));
    await send();
    server.answers['POST /sales'] = refusal(409, 'ALREADY_USED');
    await send();
    expect(result.current.perhapsDone).toBe(true);
    server.answers['POST /sales'] = DONE;
    await send();
    server.answers['POST /sales'] = refusal(409, 'ALREADY_USED');
    await send();
    expect(result.current).toMatchObject({ state: 'refused', perhapsDone: false });
});

test('a write without content has a key too', async () => {
    const server = fakeApi({ 'POST /sales': noConnection });
    const { result } = renderHook(() => useWrite(key => api('POST', '/sales', { key })));
    await act(async () => result.current.submit(undefined));
    await act(async () => result.current.submit(undefined));
    const [first, second] = server.calls.map(({ headers }) => headers.get('Idempotency-Key'));
    expect(first).toMatch(/^[0-9a-f-]{36}$/);
    expect(second).toBe(first);
});

test('labels that cannot be signed settle nothing about an earlier unclear attempt', async () => {
    const form = start(noConnection as () => Answer);
    await form.send();
    form.next(refusal(503, 'LABELS_UNAVAILABLE'));
    await form.retry();
    expect(form.result.current.state).toBe('unknown');
    form.next(DONE);
    await form.retry();
    expect(new Set(form.keys()).size).toBe(1);
    expect(form.result.current.state).toBe('committed');
});

test('labels that cannot be signed at the first attempt are a refusal, and the key stays free', async () => {
    const form = start(refusal(503, 'LABELS_UNAVAILABLE'));
    await form.send();
    expect(form.result.current.state).toBe('refused');
    form.next(DONE);
    await form.send();
    expect(new Set(form.keys()).size).toBe(1);
    expect(form.result.current.state).toBe('committed');
});

test('a ledger that cannot be reached settles an earlier unclear attempt: it is recorded under the key', async () => {
    const form = start(noConnection as () => Answer);
    await form.send();
    form.next(refusal(503, 'LEDGER_UNAVAILABLE'));
    await form.retry();
    expect(form.result.current.state).toBe('refused');
    await form.send();
    const [first, second, third] = form.keys();
    expect(second).toBe(first);
    expect(third).not.toBe(first);
});

test('reset clears the result, but not the key of an unsettled write', async () => {
    const form = start(noConnection as () => Answer);
    await form.send();
    act(() => form.result.current.reset());
    expect(form.result.current.state).toBe('idle');
    expect(form.result.current.error).toBeUndefined();
    form.next({ status: 202, json: { id: 1 } });
    await form.send();
    act(() => form.result.current.reset());
    await form.send();
    expect(new Set(form.keys()).size).toBe(1);
});

test('a forgotten write is gone with its key, and nothing can repeat it', async () => {
    const form = start(noConnection as () => Answer);
    await form.send();
    act(() => form.result.current.forget({ code: 'A' }));
    expect(form.result.current.state).toBe('idle');
    await form.retry();
    expect(form.keys()).toHaveLength(1);
    form.next(DONE);
    await form.send();
    const [first, second] = form.keys();
    expect(second).not.toBe(first);
});

test.each<[string, () => Answer]>([['a lost answer', noConnection as () => Answer], ['a refusal', () => refusal(409, 'CONFLICT')]])(
    'after %s the latest write can be forgotten without its content', async (_, reply) => {
        const form = start(reply);
        await form.send();
        act(() => form.result.current.forgetLatest());
        expect(form.result.current.state).toBe('idle');
        expect(form.result.current.error).toBeUndefined();
        await form.retry();
        expect(form.keys()).toHaveLength(1);
        form.next(DONE);
        await form.send();
        const [first, second] = form.keys();
        expect(second).not.toBe(first);
    });

// A write without content is kept under the empty text.
test('forgetting the latest write when there is none forgets no other', async () => {
    const form = start({ status: 503, json: { code: 'DATABASE_UNAVAILABLE', message: '' } });
    const send = (content?: unknown) => act(async () => form.result.current.submit(content));
    await send();
    await send({ code: 'B' });
    act(() => form.result.current.forgetLatest());
    act(() => form.result.current.forgetLatest());
    await send();
    const [first, , third] = form.keys();
    expect(third).toBe(first);
});

test('forgetting one write leaves the result of a later one', async () => {
    const form = start({ status: 202, json: { id: 1 } });
    await form.send('A');
    form.next(DONE);
    await form.send('B');
    act(() => form.result.current.forget({ code: 'A' }));
    expect(form.result.current.state).toBe('committed');
});

test('with "spentWhenPending" a 202 ends the use of the key, and equal content later is a new request', async () => {
    const form = start({ status: 202, json: { id: 1 } }, { spentWhenPending: true });
    await form.send();
    expect(form.result.current).toMatchObject({ state: 'pending', data: { id: 1 } });
    await form.retry();
    expect(form.keys()).toHaveLength(1);
    await form.send();
    const [first, second] = form.keys();
    expect(second).not.toBe(first);
});

test.each<[string, () => Answer]>([['a lost answer', noConnection as () => Answer], ['an outcome for the operator', () => refusal(409, 'NOT_ON_LEDGER')]])(
    'with "spentWhenPending" %s still keeps its key, until a 202 comes for it', async (_, reply) => {
        const form = start(reply, { spentWhenPending: true });
        await form.send();
        form.next({ status: 202, json: { id: 1 } });
        await form.send();
        await form.send();
        const [first, second, third] = form.keys();
        expect(second).toBe(first);
        expect(third).not.toBe(first);
    });
