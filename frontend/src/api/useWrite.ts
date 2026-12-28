// One write to the server and what became of it. The Idempotency-Key makes a repeated request
// safe: the API does the work once for each key and repeats its answer.
import { useRef, useState } from 'react';
import { ApiError, type Answer, WAITING_FOR_LEDGER } from './client';

export type WriteState = 'idle' | 'sending' | 'committed' | 'pending' | 'refused' | 'unknown';

export interface Write<T> {
    state: WriteState;
    data?: T;
    error?: unknown;
    // Refused because the value is taken, most likely by an earlier attempt whose answer was lost.
    perhapsDone?: boolean;
    // "unique": the value that may exist only once, for a write that the API takes without a key.
    submit(content: unknown, unique?: string): void;
    retry(): void;
    reset(): void;
    forget(content: unknown): void;
    forgetLatest(): void;
}

// The API records these two as failures under the key. Nothing was written, and the same key would
// only repeat the failure. See backend/app/services/ledger.py.
const RECORDED_FAILURES = ['LEDGER_UNAVAILABLE', 'GATEWAY_ERROR'];
// The ledger may hold the write, or does, against our own record. A new key could do it a second
// time, and the old one only repeats this answer.
const OPERATOR_DECIDES = ['NOT_ON_LEDGER', 'OPERATOR_CHECK_NEEDED'];
// Answered before anything is recorded under the key. So the key stays free, and they say nothing
// about an earlier attempt with it, which may still be running.
const KEY_NOT_USED = ['NOT_AUTHENTICATED', 'CSRF_FAILED', 'FORBIDDEN', 'LABELS_UNAVAILABLE'];

const isRefusal = ({ status, code }: ApiError) =>
    RECORDED_FAILURES.includes(code) || (status < 500 && !OPERATOR_DECIDES.includes(code));

export const operatorDecides = (error: unknown) => error instanceof ApiError && OPERATOR_DECIDES.includes(error.code);

// Refusals that end by themselves once the user is signed in: the same content can go again.
export const canSendAgain = (error: unknown) =>
    error instanceof ApiError && ['NOT_AUTHENTICATED', 'CSRF_FAILED'].includes(error.code);

// JSON.stringify gives undefined for undefined.
const textOf = (content: unknown) => JSON.stringify(content) ?? '';

interface Attempt<T> {
    key: string;
    content: string;
    send(key: string): Promise<Answer<T>>;
    // An earlier request with this key may have been done.
    maybeDone: boolean;
    unique?: string;
}

export interface WriteOptions {
    // For a write that can rightly be made again with equal content on the same page, such as a second
    // shipment of the same packs after the first was rejected. A 202 then ends the use of its key: the
    // old key would bring the old answer, a success, and nothing would be done. Only where the API
    // itself refuses a second write while the first waits, and the contract by its state afterwards.
    // Without it a write that waits can be asked about again, which labels and organisations need.
    spentWhenPending?: boolean;
}

export function useWrite<T>(send: (key: string) => Promise<Answer<T>>, { spentWhenPending = false }: WriteOptions = {}): Write<T> {
    const [result, setResult] = useState<Pick<Write<T>, 'state' | 'data' | 'error' | 'perhapsDone'>>({ state: 'idle' });
    // Refs, because a second click can come before React has drawn the first.
    const sending = useRef(false);
    // Every attempt that is not settled, by its content. Its key must be used again for the same
    // content, however much else was sent in between.
    const unsettled = useRef(new Map<string, Attempt<T>>());
    const latest = useRef<string | null>(null);
    // The unique values of attempts with an unclear outcome.
    const lost = useRef(new Set<string>());

    async function run(now: Attempt<T>) {
        const keep = (maybeDone: boolean) => unsettled.current.set(now.content, { ...now, maybeDone });
        sending.current = true;
        latest.current = now.content;
        keep(now.maybeDone);
        setResult({ state: 'sending' });
        try {
            const { status, data } = await now.send(now.key);
            const pending = status === WAITING_FOR_LEDGER;
            if (pending && !spentWhenPending) {
                keep(true);
            } else {
                unsettled.current.delete(now.content);
                lost.current.delete(now.unique ?? '');
            }
            setResult({ state: pending ? 'pending' : 'committed', data });
        } catch (error) {
            const keyNotUsed = error instanceof ApiError && KEY_NOT_USED.includes(error.code);
            const maybeDone = keyNotUsed ? now.maybeDone : !(error instanceof ApiError && isRefusal(error));
            if (maybeDone || keyNotUsed) {
                keep(maybeDone);
            } else {
                unsettled.current.delete(now.content);
            }
            if (maybeDone && now.unique) {
                lost.current.add(now.unique);
            }
            const perhapsDone = error instanceof ApiError && error.code === 'ALREADY_USED' && lost.current.has(now.unique ?? '');
            setResult({ state: maybeDone ? 'unknown' : 'refused', error, perhapsDone });
        } finally {
            sending.current = false;
        }
    }

    return {
        ...result,
        // "content" is what the form holds. The same content after an unclear answer goes out
        // with the same key; any other content is a new request.
        submit(content, unique) {
            if (sending.current) {
                return;
            }
            const text = textOf(content);
            const known = unsettled.current.get(text);
            void run({ key: known?.key ?? crypto.randomUUID(), content: text, send, maybeDone: known?.maybeDone ?? false, unique });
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
        // For content whose outcome was found out in another way, or that the user gave up. Its key
        // goes, so the same content later is a new request.
        forget(content) {
            const text = textOf(content);
            const isLatest = latest.current === text;
            if (sending.current && isLatest) {
                return;
            }
            unsettled.current.delete(text);
            if (isLatest) {
                latest.current = null;
                setResult({ state: 'idle' });
            }
        },
        // The same for what was sent last, whatever the form holds by now.
        forgetLatest() {
            if (!sending.current) {
                if (latest.current !== null) {
                    unsettled.current.delete(latest.current);
                }
                latest.current = null;
                setResult({ state: 'idle' });
            }
        },
    };
}
