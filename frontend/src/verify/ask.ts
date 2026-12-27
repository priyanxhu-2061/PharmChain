// Sends the two questions of this page. Not api() of the staff pages: that one belongs to a session,
// with its CSRF token and its "session ended". Answers that are not JSON are treated as there.
import type { components } from '../api/schema';
import { TEXTS } from './texts';

export type Check = components['schemas']['CheckOut'];
export type ResultCode = Exclude<Check['result'], 'READY'>;

// NO_ANSWER: nothing came that can be read, so nobody knows what the server did.
export type Problem = 'NO_ANSWER' | 'BUSY' | 'BAD_CODE' | 'FAILED';

const field = (body: unknown, name: string): unknown =>
    typeof body === 'object' && body !== null ? (body as Record<string, unknown>)[name] : undefined;

export async function ask(
    path: 'scan' | 'redeem', body: { label: string; device: string; code?: string }, key?: string,
): Promise<Check | Problem> {
    let response: Response;
    let answer: unknown;
    try {
        response = await fetch(`/api/v1/verify/${path}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', ...(key && { 'Idempotency-Key': key }) },
            // The buyer's check has nothing to do with a member of staff who is signed in on this computer.
            credentials: 'omit',
            body: JSON.stringify(body),
        });
        answer = JSON.parse(await response.text());
    } catch {
        return 'NO_ANSWER';
    }
    if (response.ok) {
        const result = field(answer, 'result');
        const isKnown = typeof result === 'string' && (Object.hasOwn(TEXTS.results, result) || (path === 'scan' && result === 'READY'));
        return isKnown ? answer as Check : 'NO_ANSWER';
    }
    if (typeof field(answer, 'code') !== 'string') {
        return 'NO_ANSWER';
    }
    if (response.status === 429 || response.status === 503) {
        return 'BUSY';
    }
    return path === 'redeem' && response.status === 422 ? 'BAD_CODE' : 'FAILED';
}
