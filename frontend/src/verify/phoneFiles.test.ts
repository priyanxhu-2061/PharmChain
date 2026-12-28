import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { afterEach, beforeEach, expect, test } from 'vitest';

// phone-files.mjs, on a small build of its own.
let folder: string;
beforeEach(() => {
    folder = mkdtempSync(join(tmpdir(), 'phone-files-'));
    mkdirSync(join(folder, 'dist/assets'), { recursive: true });
});
afterEach(() => rmSync(folder, { recursive: true }));

const BUILT = {
    'index.html': 'assets/index-1.js assets/shared-1.js',
    'verify.html': 'assets/verify-1.js assets/shared-1.js',
    'verify-sw.js': 'verify.html',
    'assets/index-1.js': 'staff-1.js shared-1.js',
    'assets/staff-1.js': '',
    'assets/shared-1.js': 'font-1.woff2',
    'assets/font-1.woff2': '',
    'assets/verify-1.js': 'shared-1.js verify-sw.js',
};

function run(changes: Partial<typeof BUILT> = {}) {
    for (const [name, text] of Object.entries({ ...BUILT, ...changes })) {
        writeFileSync(join(folder, 'dist', name), text);
    }
    const { status, stderr } = spawnSync(process.execPath, [resolve('phone-files.mjs')], { cwd: folder, encoding: 'utf8' });
    const phone = join(folder, 'phone');
    const copied = existsSync(phone) ? readdirSync(phone, { recursive: true }).map(String).filter(name => name.includes('.')).sort() : [];
    return { status, stderr, copied };
}

test('copies the page of the buyer and what it needs, and no file of the staff pages', () => {
    expect(run()).toMatchObject({
        status: 0,
        copied: ['assets/font-1.woff2', 'assets/shared-1.js', 'assets/verify-1.js', 'verify-sw.js', 'verify.html'],
    });
});

test('copies a service worker that no file names, so that it replaces the one on the phones', () => {
    expect(run({ 'assets/verify-1.js': 'shared-1.js' })).toMatchObject({
        status: 0,
        copied: ['assets/font-1.woff2', 'assets/shared-1.js', 'assets/verify-1.js', 'verify-sw.js', 'verify.html'],
    });
});

test.each([
    ['the staff page itself', 'index.html', { 'verify-sw.js': 'verify.html index.html' }],
    ['the staff page, named by a shared file', 'index.html', { 'assets/shared-1.js': 'index.html' }],
    ['a file that the staff page names', 'assets/index-1.js', { 'verify-sw.js': 'index-1.js' }],
    ['a file that only a staff file names', 'assets/staff-1.js', { 'verify-sw.js': 'staff-1.js' }],
])('stops the build, and copies nothing, when it would copy %s', (_, file, changes) => {
    const { status, stderr, copied } = run(changes);
    expect(status).toBe(1);
    expect(stderr).toContain(file);
    expect(copied).toEqual([]);
});
