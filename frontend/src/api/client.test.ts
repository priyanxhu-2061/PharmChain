import { expect, test } from 'vitest';
import { fakeApi, noConnection, refusal, signedOut } from '../test/fakeApi';
import { api, ApiError, NoAnswer, onSessionProblem, setCsrfToken } from './client';

const OK = { status: 200, json: [] };
const failure = (promise: Promise<unknown>) => promise.then(() => undefined, (error: unknown) => error);

test('sends the CSRF token with writes only', async () => {
    const server = fakeApi({ 'GET /sales': OK, 'POST /sales': OK, 'PATCH /users/1': OK });
    setCsrfToken('secret-token');
    await api('GET', '/sales');
    await api('POST', '/sales', { body: { code: 'A' } });
    await api('PATCH', '/users/1', { body: {} });
    expect(server.calls.map(({ headers }) => headers.get('X-CSRF-Token'))).toEqual([null, 'secret-token', 'secret-token']);
    expect(server.calls[1].body).toEqual({ code: 'A' });
    expect(server.calls[1].headers.get('Content-Type')).toBe('application/json');
});

test('sends an Idempotency-Key only when one is given', async () => {
    const server = fakeApi({ 'POST /sales': OK });
    await api('POST', '/sales', { body: {}, key: 'key-1' });
    await api('POST', '/sales', { body: {} });
    expect(server.calls.map(({ headers }) => headers.get('Idempotency-Key'))).toEqual(['key-1', null]);
});

test('gives the status with the data, and no data for an empty answer', async () => {
    fakeApi({ 'POST /sales': { status: 202, json: { id: 1 } }, 'POST /auth/logout': { status: 204 } });
    expect(await api('POST', '/sales')).toEqual({ status: 202, data: { id: 1 } });
    expect(await api('POST', '/auth/logout')).toEqual({ status: 204, data: undefined });
});

test('passes on the code of an error and how long to wait', async () => {
    fakeApi({ 'POST /auth/login': refusal(429, 'TOO_MANY_ATTEMPTS', { 'Retry-After': '601' }) });
    const error = await failure(api('POST', '/auth/login'));
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 429, code: 'TOO_MANY_ATTEMPTS', retryAfter: 601 });
});

test.each([
    ['the error page of nginx', { status: 502, text: '<html>502 Bad Gateway</html>' }, 502],
    ['an error page with a 4xx status', { status: 413, text: '<html>too large</html>' }, 502],
    ['a page in place of data', { status: 200, text: '<!doctype html>' }, 502],
    ['JSON that is not our error', { status: 500, json: ['?'] }, 500],
    ['an error with nothing in it', { status: 503 }, 503],
])('turns %s into a 5xx error', async (_, answer, status) => {
    fakeApi({ 'GET /sales': answer });
    const error = await failure(api('GET', '/sales'));
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status, code: 'UNREADABLE_ANSWER' });
});

test('says so when no answer came', async () => {
    fakeApi({ 'GET /sales': noConnection });
    expect(await failure(api('GET', '/sales'))).toBeInstanceOf(NoAnswer);
});

test('reports an ended session, but not a wrong password', async () => {
    const problems: string[] = [];
    const stop = onSessionProblem(problem => problems.push(problem));
    fakeApi({
        'POST /auth/login': refusal(401, 'BAD_CREDENTIALS'), 'GET /sales': signedOut, 'POST /sales': refusal(403, 'CSRF_FAILED'),
    });
    await failure(api('POST', '/auth/login'));
    expect(problems).toEqual([]);
    await failure(api('GET', '/sales'));
    await failure(api('POST', '/sales'));
    expect(problems).toEqual(['ended', 'changed']);
    stop();
});

test('ignores a late 401 of a session that has been replaced', async () => {
    const problems: string[] = [];
    const stop = onSessionProblem(problem => problems.push(problem));
    fakeApi({ 'GET /sales': signedOut });
    setCsrfToken('old');
    const late = failure(api('GET', '/sales'));
    setCsrfToken('new');
    await late;
    expect(problems).toEqual([]);
    stop();
});
