// One plain sentence for each error code. The server's own messages are for its log and for
// developers. errors.test.ts reads the sources of the API, the gateway and the contract, and
// fails when one of them raises a code that is missing here.
import { ApiError, NoAnswer } from './client';

const OPERATOR = 'Please tell the operator of MediShield.';

export const SENTENCES: Record<string, string> = {
    // Session
    NOT_AUTHENTICATED: 'Your session has ended. Sign in to go on.',
    CSRF_FAILED: 'You signed in again in another tab. Please send this again.',
    BAD_CREDENTIALS: 'The email address or the password is wrong.',
    TOO_MANY_ATTEMPTS: 'Too many failed sign-ins. Try again later.',
    FORBIDDEN: 'Your account may not do this.',
    OWN_ACCOUNT: 'You cannot deactivate your own account or remove your own admin rights.',

    // What was entered
    INVALID_INPUT: 'Something you entered is not valid. Check the fields and try again.',
    INVALID_EXPIRY: 'The expiry date must be after today.',
    GROUP_TOO_LARGE: 'These are too many packs for one step.',
    ALREADY_USED: 'This value is already used. Choose another one.',
    NOT_FOUND: 'This was not found, or your organisation may not see it.',

    // Rules of the ledger
    UNAUTHORISED: 'Your organisation may not do this.',
    ORG_NOT_APPROVED: 'An organisation in this step is not approved by the regulator.',
    ROLE_NOT_ALLOWED: 'This kind of organisation may not do this.',
    NOT_OWNER: 'Your organisation does not hold this pack.',
    INVALID_ROUTE: 'Packs cannot be sent to this kind of organisation.',
    INVALID_STATE: 'This is not possible in the present state. Someone may have changed it. Look at the newest data.',
    ALREADY_EXISTS: 'This is already on the ledger.',
    RECALLED: 'This batch is recalled. Do not send or sell its packs.',
    EXPIRED: 'The expiry date has passed.',
    ALREADY_SOLD: 'This pack has already been sold.',
    ALREADY_REDEEMED: 'The scratch code of this pack has already been used.',
    NOT_SOLD: 'This pack has not been sold yet.',

    // Changes that meet each other
    CONFLICT: 'Something else changed at the same time, so this was not done. Look at the newest data and try again.',
    CHANGE_PENDING: 'An earlier change is still waiting for the ledger. Try again in a few minutes.',
    BATCH_NOT_READY: 'This batch is still waiting for the ledger. Try again in a few minutes.',
    UNIT_NOT_READY: 'This pack is still waiting for the ledger. Try again in a few minutes.',
    CASE_OPEN: 'This pack already has an open case. Look at the newest data.',
    CASE_CLOSED: 'This case was already closed, and nothing was changed. Look at the newest data.',
    COMMIT_FAILED: 'The ledger did not accept this, and nothing was written. Try again.',
    COMMIT_UNKNOWN: 'The ledger has not confirmed this yet.',
    IDEMPOTENCY_MISMATCH: 'This was mixed up with an earlier request and was not done. Please send it again.',

    // Faults
    LEDGER_UNAVAILABLE: 'The ledger does not answer at the moment. Try again in a few minutes.',
    LABELS_UNAVAILABLE: 'Labels cannot be signed at the moment. Try again in a few minutes.',
    DATABASE_UNAVAILABLE: 'The database does not answer at the moment. Try again in a few minutes.',
    INTERNAL: 'Something went wrong on the server. Try again. If that does not help, tell the operator of MediShield.',
    UNREADABLE_ANSWER: 'The server gave an answer that cannot be read. Try again in a few minutes.',
    GATEWAY_ERROR: `The ledger could not be used, and nothing was written. ${OPERATOR}`,
    UNKNOWN_OPERATION: `The ledger could not be used, and nothing was written. ${OPERATOR}`,
    INVALID_TOKEN: `The ledger could not be used, and nothing was written. ${OPERATOR}`,
    WRONG_ORGANISATION: `The ledger could not be used, and nothing was written. ${OPERATOR}`,
    NO_LABEL_KEY: `Labels cannot be signed at the moment, and no packs were made. ${OPERATOR}`,
    LABEL_KEY_MISMATCH: `Labels cannot be signed at the moment, and no packs were made. ${OPERATOR}`,
    WRONG_PEPPER: `Scratch codes cannot be made at the moment. ${OPERATOR}`,
    NOT_ON_LEDGER: `The ledger did not hold this when it was checked, but it may hold it by now. ${OPERATOR} Do not enter it a second time.`,
    OPERATOR_CHECK_NEEDED: `The ledger holds this, but our record says that it failed. ${OPERATOR} Do not enter it a second time.`,
};

export function sentence(error: unknown): string {
    if (error instanceof NoAnswer) {
        return 'The server did not answer. Check your connection.';
    }
    if (!(error instanceof ApiError)) {
        return 'Something went wrong. Try again, or ask your administrator.';
    }
    if (error.code === 'TOO_MANY_ATTEMPTS' && error.retryAfter) {
        const minutes = Math.ceil(error.retryAfter / 60);
        return `Too many failed sign-ins. Try again in ${minutes} ${minutes === 1 ? 'minute' : 'minutes'}.`;
    }
    return Object.hasOwn(SENTENCES, error.code) ? SENTENCES[error.code]
        : `Something went wrong (${error.code}). Try again, or ask your administrator.`;
}
