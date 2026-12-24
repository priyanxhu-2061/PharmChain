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
// The ledger may hold the write, or does, against our own record. A new key could do it a second
// time, and the old one only repeats this answer.
const OPERATOR_DECIDES = ['NOT_ON_LEDGER', 'OPERATOR_CHECK_NEEDED'];
// Answered before the API looks at the key, so they say nothing about an earlier attempt with it.
const KEY_NOT_READ = ['NOT_AUTHENTICATED', 'CSRF_FAILED', 'FORBIDDEN'];

const isRefusal = ({ status, code }: ApiError) =>
    RECORDED_FAILURES.includes(code) || (status < 500 && !OPERATOR_DECIDES.includes(code));

export const operatorDecides = (error: unknown) => error instanceof ApiError && OPERATOR_DECIDES.includes(error.code);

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
    // Every attempt that is not settled, by its content. Its key must be used again for the same
    // content, however much else was sent in between.
    const unsettled = useRef(new Map<string, Attempt<T>>());
    const latest = useRef<string | null>(null);

    async function run(now: Attempt<T>) {
        const keep = (maybeDone: boolean) => unsettled.current.set(now.content, { ...now, maybeDone });
        sending.current = true;
        latest.current = now.content;
        keep(now.maybeDone);
        setResult({ state: 'sending' });
        try {
            const { status, data } = await now.send(now.key);
            const pending = status === WAITING_FOR_LEDGER;
            if (pending) {
                keep(true);
            } else {
                unsettled.current.delete(now.content);
            }
            setResult({ state: pending ? 'pending' : 'committed', data });
        } catch (error) {
            const refused = error instanceof ApiError && isRefusal(error);
            const keyNotRead = refused && KEY_NOT_READ.includes(error.code);
            // The API gives this one also without a record under the key, so it cannot settle
            // what became of an earlier attempt.
            const settlesNothing = keyNotRead || (refused && now.maybeDone && error.code === 'LEDGER_UNAVAILABLE');
            const maybeDone = settlesNothing ? now.maybeDone : !refused;
            if (maybeDone || keyNotRead) {
                keep(maybeDone);
            } else {
                unsettled.current.delete(now.content);
            }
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
            // JSON.stringify gives undefined for undefined.
            const text = JSON.stringify(content) ?? '';
            const known = unsettled.current.get(text);
            void run({ key: known?.key ?? crypto.randomUUID(), content: text, send, maybeDone: known?.maybeDone ?? false });
        },
        // Repeats what was sent last, whatever the form holds by now. Does nothing if that is settled.
        retry() {
            const last = latest.current === null ? undefined : unsettled.current.get(latest.current);
            if (!sending.current && last) {
                void run(last);
            }
        },
        // Clears the result only. Entering unsettled content again must still not do it twice.
        reset() {
            if (!sending.current) {
                setResult({ state: 'idle' });
            }
        },
    };
}
