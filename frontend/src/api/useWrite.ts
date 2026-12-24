// One write to the server and what became of it. The Idempotency-Key makes a repeated request
// safe: the API does the work once for each key and repeats its answer.
import { useRef, useState } from 'react';
import { ApiError, type Answer, WAITING_FOR_LEDGER } from './client';

export type WriteState = 'idle' | 'sending' | 'committed' | 'pending' | 'refused' | 'unknown';

export interface Write<T> {
    state: WriteState;
    data?: T;
    error?: unknown;
    submit(content: unknown): void;
    retry(): void;
    reset(): void;
}

// The API records these two as failures under the key, or fails before it uses the key. Nothing
// was written, and the same key would only repeat the failure. See backend/app/services/ledger.py.
const RECORDED_FAILURES = ['LEDGER_UNAVAILABLE', 'GATEWAY_ERROR'];
// A 409, but the ledger may hold the write by now: a new key could do it a second time.
const NOT_CERTAIN = ['NOT_ON_LEDGER'];
// Answered before the API looks at the key, so they say nothing about an earlier attempt with it.
const KEY_NOT_READ = ['NOT_AUTHENTICATED', 'CSRF_FAILED', 'FORBIDDEN'];

const isRefusal = ({ status, code }: ApiError) =>
    RECORDED_FAILURES.includes(code) || (status < 500 && !NOT_CERTAIN.includes(code));

// Refusals that end by themselves once the user is signed in: the same content can go again.
export const canSendAgain = (error: unknown) =>
    error instanceof ApiError && ['NOT_AUTHENTICATED', 'CSRF_FAILED'].includes(error.code);

interface Attempt<T> {
    key: string;
    content: string;
    send(key: string): Promise<Answer<T>>;
    // An earlier request with this key may have been done.
    maybeDone: boolean;
}

export function useWrite<T>(send: (key: string) => Promise<Answer<T>>): Write<T> {
    const [result, setResult] = useState<Pick<Write<T>, 'state' | 'data' | 'error'>>({ state: 'idle' });
    // Refs, because a second click can come before React has drawn the first.
    const sending = useRef(false);
    // Kept only as long as its key must be used again for the same content.
    const attempt = useRef<Attempt<T> | null>(null);

    async function run(now: Attempt<T>) {
        sending.current = true;
        attempt.current = now;
        setResult({ state: 'sending' });
        try {
            const { status, data } = await now.send(now.key);
            const pending = status === WAITING_FOR_LEDGER;
            attempt.current = pending ? { ...now, maybeDone: true } : null;
            setResult({ state: pending ? 'pending' : 'committed', data });
        } catch (error) {
            const refused = error instanceof ApiError && isRefusal(error);
            const keyNotRead = refused && KEY_NOT_READ.includes(error.code);
            const maybeDone = keyNotRead ? now.maybeDone : !refused;
            attempt.current = refused && !keyNotRead ? null : { ...now, maybeDone };
            setResult({ state: maybeDone ? 'unknown' : 'refused', error });
        } finally {
            sending.current = false;
        }
    }

    return {
        ...result,
        // "content" is what the form holds. The same content after an unclear answer goes out
        // with the same key; any other content is a new request.
        submit(content) {
            if (sending.current) {
                return;
            }
            const text = JSON.stringify(content);
            const last = attempt.current;
            void run(last?.content === text ? { ...last, send }
                : { key: crypto.randomUUID(), content: text, send, maybeDone: false });
        },
        // Repeats what was sent, whatever the form holds by now.
        retry() {
            if (!sending.current && attempt.current) {
                void run(attempt.current);
            }
        },
        reset() {
            if (sending.current) {
                return;
            }
            // The key of an unknown outcome stays: entering the same again must not do it twice.
            if (result.state !== 'unknown') {
                attempt.current = null;
            }
            setResult({ state: 'idle' });
        },
    };
}
