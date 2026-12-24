import { expect, test } from 'vitest';
import { ApiError, NoAnswer } from './client';
import { SENTENCES, sentence } from './errors';

// The source files of everything that can raise a code. Read here, so that a code added there
// later fails this test until it has a sentence.
const python = import.meta.glob<string>('../../../backend/app/**/*.py', { query: '?raw', import: 'default', eager: true });
const gateway = import.meta.glob<string>('../../../gateway/src/**/*.ts', { query: '?raw', import: 'default', eager: true });
const contract = import.meta.glob<string>('../../../chaincode/src/**/*.ts', { query: '?raw', import: 'default', eager: true });

// Each pattern finds a call that raises an error; its group is where the code stands.
const PYTHON = [
    /(?<!class )\bApiError\(\s*(?:[^,()]|\([^)]*\))+,\s*([^,]+),/g,
    /\breply\(\s*\d+,\s*([^,]+),/g,
    /(?<!class )\b(?:failure|LedgerRefused)\(\s*([^,)]+)[,)]/g,
];
const TYPESCRIPT = [/\bnew ApiError\(\s*[^,]+,\s*([^,]+),/g, /\bfail\(\s*([^,)]+),/g];
// Places that only pass on a code raised elsewhere, or define the function that does.
const PASSED_ON: Record<string, string[]> = {
    'backend/app/services/ledger.py': ['code', 'code: str', 'refused.code', 'row.error_code'],
    'backend/app/services/gateway.py': ['code'],
    'backend/app/services/units.py': ['refused.code'],
    'backend/app/services/organisations.py': ['refused.code'],
    'gateway/src/fabric.ts': ['code'],
    'chaincode/src/support.ts': ['code: string'],
};

function raised(files: Record<string, string>, patterns: RegExp[]) {
    const codes = new Set<string>();
    const unclear: string[] = [];
    for (const [file, text] of Object.entries(files)) {
        // Constants such as NOT_ON_LEDGER = "NOT_ON_LEDGER", used by name in a call.
        const constants = new Map([...text.matchAll(/^([A-Z_]+) = "([A-Z_]+)"$/gm)].map(([, name, value]) => [name, value]));
        for (const [name, value] of constants) {
            if (name === value) {
                codes.add(value);
            }
        }
        for (const [, code] of patterns.flatMap(pattern => [...text.matchAll(pattern)])) {
            const written = /^["']([A-Z_]+)["']$/.exec(code)?.[1] ?? constants.get(code);
            if (written) {
                codes.add(written);
            } else if (!PASSED_ON[file.replace(/^[./]+/, '')]?.includes(code)) {
                unclear.push(`${file}: ${code}`);
            }
        }
    }
    return { codes: [...codes].sort(), unclear };
}

test.each([
    ['API', python, PYTHON, ['BAD_CREDENTIALS', 'ALREADY_USED', 'NOT_ON_LEDGER', 'GATEWAY_ERROR', 'INTERNAL']],
    ['gateway', gateway, TYPESCRIPT, ['CONFLICT', 'LABEL_KEY_MISMATCH']],
    ['contract', contract, TYPESCRIPT, ['ALREADY_SOLD', 'RECALLED', 'INVALID_ROUTE']],
])('every code raised by the %s has a sentence', (_, files, patterns, known) => {
    const { codes, unclear } = raised(files, patterns);
    // Shows that the files were found and are still understood.
    expect(codes).toEqual(expect.arrayContaining(known));
    expect(unclear).toEqual([]);
    expect(codes.filter(code => !Object.hasOwn(SENTENCES, code))).toEqual([]);
});

test('an unknown code gets a general sentence that names it', () => {
    expect(sentence(new ApiError(418, 'TEAPOT', 'raw text'))).toBe('Something went wrong (TEAPOT). Try again, or ask your administrator.');
    expect(sentence(new ApiError(500, 'constructor', 'raw text'))).toContain('Something went wrong');
    expect(sentence(new Error('raw text'))).toBe('Something went wrong. Try again, or ask your administrator.');
});

test('a lost connection has its own sentence', () => {
    expect(sentence(new NoAnswer())).toMatch(/server did not answer/);
});

test.each([[30, '1 minute.'], [60, '1 minute.'], [61, '2 minutes.'], [900, '15 minutes.']])(
    'too many attempts: %i seconds are shown as %s', (retryAfter, words) => {
        expect(sentence(new ApiError(429, 'TOO_MANY_ATTEMPTS', '', retryAfter))).toContain(`Try again in ${words}`);
    });
