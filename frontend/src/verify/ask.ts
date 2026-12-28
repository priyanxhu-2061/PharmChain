// Sends the two questions of this page. Not api() of the staff pages: that one belongs to a session,
// with its CSRF token and its "session ended". Answers that are not JSON are treated as there.
import type { components } from '../api/schema';

export type Check = components['schemas']['CheckOut'];
export type ResultCode = Exclude<Check['result'], 'READY'>;

// NO_ANSWER: nothing came that can be read, so nobody knows what the server did.
export type Problem = 'NO_ANSWER' | 'BUSY' | 'BAD_CODE' | 'FAILED';

// How long to wait for the whole answer. A connection can die without a word, and the buyer would wait
// for ever. The code takes longer, because the ledger has to confirm its use.
const LIMIT_MS = { scan: 30_000, redeem: 60_000 };
// For a label while the browser says that there is no connection. It is asked all the same, because a
// server on this computer still answers. That it says there is one means nothing.
const OFFLINE_MS = 5_000;

// What each question can be answered with.
const FOR_LABEL: Check['result'][] = ['READY', 'NOT_REGISTERED', 'RECORD_MISMATCH', 'RECALLED'];
const FOR_CODE: Check['result'][] = [
    'NOT_REGISTERED', 'RECORD_MISMATCH', 'RECALLED', 'TRY_LATER', 'WRONG_CODE', 'NO_SALE', 'ALREADY_CHECKED', 'ALREADY_USED', 'WAITING', 'PASSED',
];
const RESULTS = { scan: FOR_LABEL, redeem: FOR_CODE };

const field = (body: unknown, name: string): unknown =>
    typeof body === 'object' && body !== null ? (body as Record<string, unknown>)[name] : undefined;

// Without a word on expiry, recall or, after the code, unusual activity, a pack could look like a clean
// pass.
const isCheck = (body: unknown, path: 'scan' | 'redeem'): body is Check =>
    (RESULTS[path] as unknown[]).includes(field(body, 'result')) &&
    ['expired', 'recallRequested', ...(path === 'redeem' ? ['unusualActivity'] : [])].every(name => typeof field(body, name) === 'boolean');

export async function ask(
    path: 'scan' | 'redeem', body: { label: string; device: string; code?: string }, key?: string,
): Promise<Check | Problem> {
    let response: Response;
    let answer: unknown;
    const limit = new AbortController();
    const timer = setTimeout(() => limit.abort(), path === 'scan' && !navigator.onLine ? OFFLINE_MS : LIMIT_MS[path]);
    try {
        response = await fetch(`/api/v1/verify/${path}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', ...(key && { 'Idempotency-Key': key }) },
            // The buyer's check has nothing to do with a member of staff who is signed in on this computer.
            credentials: 'omit',
            body: JSON.stringify(body),
            signal: limit.signal,
        });
        // Under the same limit: the body can stop halfway.
        answer = JSON.parse(await response.text());
    } catch {
        return 'NO_ANSWER';
    } finally {
        clearTimeout(timer);
    }
    if (response.ok) {
        return isCheck(answer, path) ? answer : 'NO_ANSWER';
    }
    if (typeof field(answer, 'code') !== 'string') {
        return 'NO_ANSWER';
    }
    if (response.status === 429 || response.status === 503) {
        return 'BUSY';
    }
    return path === 'redeem' && response.status === 422 ? 'BAD_CODE' : 'FAILED';
}
