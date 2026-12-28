import { createHash } from 'node:crypto';
import { build, type Rolldown } from 'vite';
import { beforeAll, expect, test } from 'vitest';

// Looks at what the build makes.
let output: Rolldown.RolldownOutput['output'];
const textOf = (name: string) => {
    const file = output.find(({ fileName }) => fileName === name)!;
    return file.type === 'chunk' ? file.code : file.source;
};
beforeAll(async () => {
    ({ output } = await build({ logLevel: 'silent', build: { write: false } }) as Rolldown.RolldownOutput);
}, 60_000);

const worker = () => String(textOf('verify-sw.js'));
const listed = () => JSON.parse(/^const FILES=(\{.*?\})/.exec(worker())![1]) as Record<string, string>;

test('the service worker lists the page, all its scripts and styles, and the fonts of its letters', () => {
    const page = String(textOf('verify.html'));
    const named = [...page.matchAll(/(?:src|href)="(\/assets\/[^"]+)"/g)].map(([, path]) => path);
    expect(named.length).toBeGreaterThan(2);
    const fonts = Object.keys(listed()).filter(path => path.endsWith('.woff2'));
    expect(Object.keys(listed()).sort()).toEqual(['/verify', ...named, ...fonts].sort());
    expect(fonts.map(path => /fira-sans-(.*)-normal/.exec(path)![1]).sort()).toEqual(['latin-400', 'latin-600']);
    // Scripts load no others that the page does not name.
    const code = named.filter(path => path.endsWith('.js')).map(path => String(textOf(path.slice(1)))).join();
    expect([...code.matchAll(/[\w-]+-[\w-]{8}\.js/g)].map(([name]) => `/assets/${name}`).filter(path => !named.includes(path))).toEqual([]);
});

test('each file is listed with the hash of its contents', () => {
    for (const [path, hash] of Object.entries(listed())) {
        const contents = textOf(path === '/verify' ? 'verify.html' : path.slice(1));
        expect(hash, path).toBe(`sha256-${createHash('sha256').update(contents).digest('base64')}`);
    }
});

test('it is one plain script with a version of its own', () => {
    expect(worker()).toMatch(/,VERSION="[0-9a-f]{16}";/);
    expect(worker()).not.toMatch(/\bimport\b|\bexport\b/);
});

test('the staff pages have neither a service worker nor localStorage', () => {
    const chunks = new Map(output.filter(file => file.type === 'chunk').map(chunk => [chunk.fileName, chunk]));
    const codeOf = (page: string) => {
        const names = new Set<string>([[...chunks.values()].find(({ facadeModuleId }) => facadeModuleId?.endsWith(`/${page}`))!.fileName]);
        for (const name of names) {
            [...chunks.get(name)!.imports, ...chunks.get(name)!.dynamicImports].forEach(next => names.add(next));
        }
        return String(textOf(page)) + [...names].map(name => chunks.get(name)!.code).join();
    };
    const NOT_FOR_STAFF = /serviceWorker|verify-sw|localStorage|manifest\.webmanifest/;
    expect(codeOf('index.html')).not.toMatch(NOT_FOR_STAFF);
    expect(codeOf('verify.html')).toMatch(NOT_FOR_STAFF);
});
