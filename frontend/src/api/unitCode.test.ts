import { expect, test } from 'vitest';
import { readUnitCode } from './unitCode';

const CODE = 'FDTDBJRGYACPVWLSAE3LH6HXZE';
const base64url = (text: string) => btoa(String.fromCharCode(...new TextEncoder().encode(text)))
    .replaceAll('+', '-').replaceAll('/', '_').replaceAll('=', '');
// As gateway/src/labels.ts makes it: the payload in canonical JSON, a dot, a signature of 64 bytes.
const qrText = (u: unknown, more: object = {}) =>
    `https://localhost:5173/verify#${base64url(JSON.stringify({ b: 'औषधि-1 ~~~???', e: '2028-01-01', m: 'PCM', o: 'ManufacturerMSP', u, v: 1, ...more }))}.${base64url('s'.repeat(64))}`;

test.each([
    ['as printed', CODE],
    ['in small letters', CODE.toLowerCase()],
    ['with spaces and line breaks', ` FDTDB JRGYA\nCPVWLSAE3LH6HXZE `],
    ['with hyphens', 'FDTDBJRGYACPV-WLSAE3LH6HXZE'],
    ['as the whole QR text', qrText(CODE)],
    ['as the QR text with a line end from a scanner', `${qrText(CODE)}\r\n`],
])('a code %s is read', (_, text) => {
    expect(readUnitCode(text)).toBe(CODE);
});

test.each([
    ['nothing', ''],
    ['too short', CODE.slice(1)],
    ['too long', `${CODE}A`],
    ['a character that no code has', `${CODE.slice(1)}1`],
    // Their capitals are plain letters.
    ['a letter without a dot', `ı${CODE.slice(1)}`],
    ['a sharp s in place of two letters', `${CODE.slice(2)}ß`],
    ['a long s', `ſ${CODE.slice(1)}`],
    ['another web address', `https://example.com/${CODE}`],
    ['a QR text without its signature', qrText(CODE).split('.')[0]],
    ['a QR text that is not base64', 'https://localhost:5173/verify#ab~c.def'],
    ['a payload of an impossible length', 'https://localhost:5173/verify#abcde.def'],
    ['a payload that is not JSON', `https://localhost:5173/verify#${base64url('hello')}.abc`],
    ['a payload that is null', `https://localhost:5173/verify#${base64url('null')}.abc`],
    ['a payload without a unit', qrText(undefined)],
    ['a unit that is no text', qrText(26)],
    ['a unit that is no code', qrText('../../users')],
])('%s is no code', (_, text) => {
    expect(readUnitCode(text)).toBeNull();
});
