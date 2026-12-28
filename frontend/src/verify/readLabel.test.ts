import { expect, test } from 'vitest';
import vectors from '../../../docs/label-vectors.json';
import { readLabel, signedBy } from './label';

const [first] = vectors.vectors;
const FIELDS = JSON.parse(first.payload) as Record<string, unknown>;
const encoded = (content: string | Uint8Array) => Buffer.from(content).toString('base64url');
const labelOf = (payload: string | Uint8Array, signature = first.signature) => `${encoded(payload)}.${signature}`;

test.each(vectors.vectors)('a label is read, and only its right signature is accepted: $name', async ({ payload, signature, invalidSignature, publicKey }) => {
    const { b, e, m, o, u } = JSON.parse(payload) as Record<string, string>;
    expect(readLabel(labelOf(payload, signature))).toEqual({ batchNo: b, expiryDate: e, medicineCode: m, mspId: o, unitCode: u });
    expect(await signedBy(labelOf(payload, signature), publicKey)).toBe(true);
    expect(await signedBy(labelOf(payload, invalidSignature), publicKey)).toBe(false);
    expect(await signedBy(labelOf(payload.replace('"v":1', '"v":2'), signature), publicKey)).toBe(false);
});

// The same cases as in backend/tests/test_labels.py.
test.each([
    ['nothing', ''], ['a dot', '.'], ['no dot', 'no-dot'], ['no content', `.${first.signature}`], ['no signature', `${encoded(first.payload)}.`],
    ['a third part', `${labelOf(first.payload)}.more`], ['a new line at the end', `${labelOf(first.payload)}\n`], ['padding', `${labelOf(first.payload)}==`],
    ['a space before it', ` ${labelOf(first.payload)}`], ['the other base64', `a+b/.${first.signature}`], ['another letter', `é.${first.signature}`],
    ['five characters, which are never base64', `abcde.${first.signature}`], ['no JSON', labelOf('not json')], ['deep brackets', labelOf('['.repeat(700))],
    ['a list', labelOf('[]')], ['null', labelOf('null')], ['no UTF-8', labelOf(new Uint8Array([0xff, 0xfe]))],
    ['a byte that is no UTF-8 in its text', labelOf(Buffer.from(first.payload.replace('PCM-', '\u00ff'), 'latin1'))],
    ['UTF-16', labelOf(Buffer.from(first.payload, 'utf16le'))], ['a mark before the text', labelOf(`\ufeff${first.payload}`)],
    ['a signature that is too short', labelOf(first.payload, 'AAAA')], ['a text too long for a label', 'A'.repeat(1001)],
])('%s is no label', (_, text) => {
    expect(readLabel(text)).toBeNull();
});

test.each([
    { x: 'more' }, { v: 2 }, { v: '1' }, { v: true }, { v: null }, { b: 7 }, { e: null }, { m: ['PCM500'] },
    { o: '' }, { o: 'A\u0000' }, { o: '\ud800' }, { u: 'A'.repeat(65) }, { u: 'A B' }, { u: 'A\n' },
])('a record with %j is no label', change => {
    expect(readLabel(labelOf(JSON.stringify({ ...FIELDS, ...change })))).toBeNull();
});

test.each(Object.keys(FIELDS))('a record without "%s" is no label', missing => {
    expect(readLabel(labelOf(JSON.stringify({ ...FIELDS, [missing]: undefined })))).toBeNull();
});

test.each([
    ['1.0 as its version', first.payload.replace('"v":1', '"v":1.0')], ['a field twice', first.payload.replace('{', '{"b":"other",')],
    ['a space', first.payload.replace(',', ', ')],
])('a record with %s is not the one form that a gateway writes', (_, payload) => {
    expect(payload).not.toBe(first.payload);
    expect(readLabel(labelOf(payload))).toBeNull();
});

test('a label has at most 1000 characters', () => {
    // Four characters for every three bytes, and the dot and the signature.
    const ofLength = (length: number) => {
        const start = JSON.stringify({ ...FIELDS, b: '' }).length;
        return labelOf(JSON.stringify({ ...FIELDS, b: 'b'.repeat(Math.floor((length - 87) * 3 / 4) - start) }));
    };
    expect(ofLength(1000).length).toBeGreaterThan(998);
    expect(ofLength(1000).length).toBeLessThanOrEqual(1000);
    expect(readLabel(ofLength(1000))).not.toBeNull();
    expect(readLabel(ofLength(1004))).toBeNull();
});
