import { expect, test } from 'vitest';
import vectors from '../../../docs/label-vectors.json';
import { labelFrom } from './label';

const labels = vectors.vectors.map(({ payload, signature }) => `${Buffer.from(payload).toString('base64url')}.${signature}`);

test('a label is read from the address on any computer, and alone', () => {
    for (const label of labels) {
        expect(labelFrom(`https://localhost:5173/verify#${label}`)).toBe(label);
        // The computer had another address when this one was printed.
        expect(labelFrom(`https://192.168.1.20:5174/verify#${label}`)).toBe(label);
        expect(labelFrom(`#${label}`)).toBe(label);
        expect(labelFrom(label)).toBe(label);
    }
});

test.each([
    ['nothing', ''], ['an address', 'https://example.com/'], ['a bare address', 'www.example.com'], ['an address with a place in it', 'https://example.com/a#part.two'],
    ['a label without its signature', labels[0].split('.')[0]], ['a label that was cut', labels[0].slice(0, -1)],
    ['a label with something behind it', `${labels[0]}/`], ['a label in the query', `https://localhost:5173/verify?${labels[0]}`],
    ['a script', 'javascript:alert(1)'], ['a text too long for a label', `${'A'.repeat(1000)}.${'A'.repeat(86)}`],
])('%s is no label', (_, text) => {
    expect(labelFrom(text)).toBeNull();
});
