// The only place that talks to the server.
import type { components } from './schema';

export type Schemas = components['schemas'];

// Written by hand, because openapi.json lists neither: every error is {"code", "message"}, and a
// write answers 202 when the ledger has not confirmed it yet.
export const WAITING_FOR_LEDGER = 202;
interface ErrorBody {
    code: string;
    message: string;
}

export class ApiError extends Error {
    constructor(readonly status: number, readonly code: string, message: string, readonly retryAfter?: number) {
        super(message);
    }
}

// No answer came, so nobody knows whether the server did what was asked.
export class NoAnswer extends Error {}

export interface Answer<T> {
    status: number;
    data: T;
}

// Kept in memory only. The session itself is in a cookie that no script can read.
let csrfToken = '';
export function setCsrfToken(token: string) {
    csrfToken = token;
}

// "ended": nobody is signed in any more. "changed": the cookie is of a newer sign-in, made in
// another tab, and our CSRF token is not.
export type SessionProblem = 'ended' | 'changed';
const PROBLEMS: Record<string, SessionProblem> = { NOT_AUTHENTICATED: 'ended', CSRF_FAILED: 'changed' };
const listeners = new Set<(problem: SessionProblem) => void>();
export function onSessionProblem(listener: (problem: SessionProblem) => void) {
    listeners.add(listener);
    return () => void listeners.delete(listener);
}

const isErrorBody = (body: unknown): body is ErrorBody =>
    typeof body === 'object' && body !== null && 'code' in body && typeof body.code === 'string'
    && 'message' in body && typeof body.message === 'string';

function read(text: string): { json: unknown } | null {
    try {
        return { json: JSON.parse(text) };
    } catch {
        return null;
    }
}

export async function api<T>(
    method: 'GET' | 'POST' | 'PATCH', path: string,
    { body, key, signal }: { body?: unknown; key?: string; signal?: AbortSignal } = {},
): Promise<Answer<T>> {
    const sentWith = csrfToken;
    const headers: Record<string, string> = {};
    if (body !== undefined) {
        headers['Content-Type'] = 'application/json';
    }
    if (method !== 'GET') {
        headers['X-CSRF-Token'] = sentWith;
    }
    if (key) {
        headers['Idempotency-Key'] = key;
    }

    let response: Response;
    let text: string;
    try {
        response = await fetch(`/api/v1${path}`, {
            method, headers, signal, body: body === undefined ? undefined : JSON.stringify(body),
        });
        text = await response.text();
    } catch {
        throw new NoAnswer('the server did not answer');
    }

    const { status } = response;
    const parsed = status === 204 ? { json: undefined } : read(text);
    if (response.ok && parsed) {
        return { status, data: parsed.json as T };
    }
    const error = parsed?.json;
    if (response.ok || !isErrorBody(error)) {
        // Not from our API but from something before it, whatever status it chose. A 5xx, so that
        // a write counts as unknown and not as refused.
        throw new ApiError(status >= 500 ? status : 502, 'UNREADABLE_ANSWER', 'the answer cannot be read');
    }
    const { code, message } = error;
    // A late answer to a request of an earlier session says nothing about this one.
    if (Object.hasOwn(PROBLEMS, code) && sentWith === csrfToken) {
        listeners.forEach(listener => listener(PROBLEMS[code]));
    }
    throw new ApiError(status, code, message, Number(response.headers.get('Retry-After')) || undefined);
}
