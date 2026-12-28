import { beforeEach, expect, test, vi } from 'vitest';

const PLACE = 'medishield-device';
const FORM = /^[A-Za-z0-9_-]{43}$/;

// Each test opens the page anew: the module keeps the secret in memory.
const openPage = async () => (vi.resetModules(), (await import('./device')).device);
const refuse = (method: 'getItem' | 'setItem') => vi.spyOn(Storage.prototype, method).mockImplementation(() => {
    throw new DOMException('refused', 'SecurityError');
});

beforeEach(() => localStorage.clear());

test('the secret is 32 random bytes, and the next visit finds it again', async () => {
    const first = (await openPage())();
    expect(first.kept).toBe(true);
    expect(first.secret).toMatch(FORM);
    expect(Buffer.from(first.secret, 'base64url')).toHaveLength(32);
    expect(localStorage.getItem(PLACE)).toBe(first.secret);
    expect((await openPage())()).toEqual(first);
    localStorage.clear();
    expect((await openPage())().secret).not.toBe(first.secret);
});

test.each(['', 'damaged', `${'A'.repeat(43)}\n`, 'A'.repeat(44)])('a damaged value (%j) is replaced', async damaged => {
    localStorage.setItem(PLACE, damaged);
    const { secret, kept } = (await openPage())();
    expect(kept).toBe(true);
    expect(secret).toMatch(FORM);
    expect(localStorage.getItem(PLACE)).toBe(secret);
});

test.each(['getItem', 'setItem'] as const)('when %s is refused, one secret serves as long as the page is open', async method => {
    refuse(method);
    const device = await openPage();
    const first = device();
    expect(first.kept).toBe(false);
    expect(first.secret).toMatch(FORM);
    expect(device()).toEqual(first);
});

test('a browser that takes the value and forgets it does not count as one that keeps it', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {});
    expect((await openPage())().kept).toBe(false);
});

test('a value that is deleted while the page is open is stored again', async () => {
    const device = await openPage();
    const first = device();
    localStorage.clear();
    expect(device()).toEqual(first);
    expect(localStorage.getItem(PLACE)).toBe(first.secret);
});

test('the stored secret wins over the one in memory, so that two tabs are one device', async () => {
    const device = await openPage();
    device();
    const other = 'B'.repeat(43);
    localStorage.setItem(PLACE, other);
    expect(device()).toEqual({ secret: other, kept: true });
});
