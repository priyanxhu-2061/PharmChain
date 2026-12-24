// Stands in for the server: answers fetch() from a table and remembers what was asked.
import { vi } from 'vitest';

export interface Call {
    method: string;
    path: string; // without /api/v1, with the query
    headers: Headers;
    body: unknown;
}
export interface Answer {
    status: number;
    json?: unknown;
    text?: string;
    headers?: Record<string, string>;
}
type Handler = (call: Call) => Answer | Promise<Answer>;

export const refusal = (status: number, code: string, headers?: Record<string, string>): Answer =>
    ({ status, json: { code, message: `the server's words for ${code}` }, headers });
export const signedOut = refusal(401, 'NOT_AUTHENTICATED');

export function person(role: string, more: object = {}) {
    const user = {
        id: `id-${role}`, email: `${role.toLowerCase()}@medishield.example`, organisationId: `org-${role}`,
        mspId: `${role}MSP`, role, isAdmin: true, isActive: true, ...more,
    };
    return { status: 200, json: { user, csrfToken: `token-${user.id}` } };
}

export const noConnection: Handler = () => {
    throw new TypeError('Failed to fetch');
};

// The key of an entry is "GET /stock", without the query.
export function fakeApi(answers: Record<string, Answer | Handler>) {
    const calls: Call[] = [];
    vi.stubGlobal('fetch', async (url: string, init: RequestInit = {}) => {
        const call: Call = {
            method: init.method ?? 'GET',
            path: url.replace(/^\/api\/v1/, ''),
            headers: new Headers(init.headers),
            body: init.body === undefined ? undefined : JSON.parse(String(init.body)),
        };
        calls.push(call);
        const answer = answers[`${call.method} ${call.path.split('?')[0]}`];
        if (!answer) {
            throw new Error(`the test has no answer for ${call.method} ${call.path}`);
        }
        const { status, json, text, headers } = typeof answer === 'function' ? await answer(call) : answer;
        return new Response(json === undefined ? text ?? null : JSON.stringify(json), { status, headers });
    });
    const to = (route: string) => calls.filter(({ method, path }) => `${method} ${path.split('?')[0]}` === route);
    return { answers, calls, to };
}

// A promise that the test settles itself, for "while it is being sent".
export function later<T>() {
    let settle!: (value: T) => void;
    const promise = new Promise<T>(done => {
        settle = done;
    });
    return { promise, settle };
}
