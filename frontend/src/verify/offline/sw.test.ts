import { expect, test, vi } from 'vitest';
import { bundle } from './testing';

const HOME = 'https://localhost:5173';
const LIST = '/api/v1/verify/offline-bundle';
const FILES = { '/verify': 'sha256-page', '/assets/verify-1.js': 'sha256-code' };

// Stands in for the browser: its caches, which outlive a version, and what it asks of the worker.
function browser() {
    const stored = new Map<string, Map<string, Response>>();
    const caches = {
        async open(name: string) {
            const content = stored.get(name) ?? new Map<string, Response>();
            stored.set(name, content);
            return { put: async (path: string, answer: Response) => void content.set(path, answer) };
        },
        match: async (path: string, { cacheName }: { cacheName: string }) => stored.get(cacheName)?.get(path)?.clone(),
        keys: async () => [...stored.keys()],
        delete: async (name: string) => stored.delete(name),
    };
    const server = { answer: async (path: string): Promise<Response> => new Response(`${path} of the server`), asked: [] as [string, RequestInit | undefined][] };
    async function start(version: string, files: Record<string, string> = FILES) {
        const listeners = new Map<string, (event: object) => void>();
        const claim = vi.fn();
        vi.stubGlobal('self', { location: new URL(`${HOME}/verify-sw.js`), clients: { claim }, addEventListener: (name: string, run: (event: object) => void) => listeners.set(name, run) });
        vi.stubGlobal('caches', caches);
        vi.stubGlobal('FILES', files);
        vi.stubGlobal('VERSION', version);
        vi.stubGlobal('fetch', (asked: string | Request, init?: RequestInit) => {
            const path = typeof asked === 'string' ? asked : new URL(asked.url).pathname;
            server.asked.push([path, init]);
            return server.answer(path);
        });
        vi.resetModules();
        await import('./sw');
        const run = async (name: string) => {
            const waits: Promise<unknown>[] = [];
            listeners.get(name)!({ waitUntil: (work: Promise<unknown>) => waits.push(work) });
            await Promise.all(waits);
        };
        return {
            claim,
            install: () => run('install'),
            activate: () => run('activate'),
            // undefined: the worker leaves the request to the browser.
            ask(address: string, init?: RequestInit) {
                let answer: Promise<Response> | undefined;
                const waits: Promise<unknown>[] = [];
                listeners.get('fetch')!({
                    request: new Request(new URL(address, HOME), init),
                    respondWith: (given: Promise<Response>) => void (answer = given),
                    waitUntil: (work: Promise<unknown>) => waits.push(work),
                });
                return answer && { text: answer.then(given => given.text()), done: () => Promise.all(waits) };
            },
        };
    }
    async function installed(version = 'v1') {
        const worker = await start(version);
        await worker.install();
        await worker.activate();
        server.asked.length = 0;
        return worker;
    }
    return { stored, caches, server, start, installed };
}
const offline = () => Promise.reject(new TypeError('Failed to fetch'));
const never = () => new Promise<Response>(() => undefined);
const told = (list: object) => async () => new Response(JSON.stringify(list));

test('it keeps exactly its files, each only with the contents of this version', async () => {
    const { stored, server, start } = browser();
    const worker = await start('v1');
    await worker.install();
    await worker.activate();
    expect([...stored.keys()]).toEqual(['medishield-verify-files-v1']);
    expect([...stored.get('medishield-verify-files-v1')!.keys()]).toEqual(Object.keys(FILES));
    expect(server.asked.map(([path, init]) => [path, init?.integrity, init?.redirect, init?.credentials]))
        .toEqual(Object.entries(FILES).map(([path, hash]) => [path, hash, 'error', 'omit']));
    expect(worker.claim).toHaveBeenCalledOnce();
});

test.each([
    ['is missing', async () => new Response('', { status: 404 })], ['has other contents or no connection', offline], ['came in part', async () => new Response('x', { status: 206 })],
])('an install where one file %s stores nothing and leaves the old version as it was', async (_, broken) => {
    const { stored, server, installed, start } = browser();
    const old = await installed();
    server.answer = path => path.startsWith('/assets/') ? broken() : Promise.resolve(new Response('new page'));
    await expect((await start('v2')).install()).rejects.toThrow();
    expect([...stored.keys()]).toEqual(['medishield-verify-files-v1']);
    server.answer = offline;
    expect(await old.ask('/verify')!.text).toBe('/verify of the server');
});

test('the files of an old version go when the new one takes over, and not before; the list and foreign caches stay', async () => {
    const { stored, caches, server, installed, start } = browser();
    const old = await installed();
    server.answer = told(bundle);
    await old.ask(LIST)!.done();
    await caches.open('of-somebody-else');
    server.answer = async path => new Response(`${path}, new`);
    const next = await start('v2');
    await next.install();
    server.answer = offline;
    expect(await old.ask('/verify')!.text).toBe('/verify of the server');
    expect(await old.ask('/assets/verify-1.js')!.text).toBe('/assets/verify-1.js of the server');
    await next.activate();
    expect([...stored.keys()].sort()).toEqual(['medishield-verify-files-v2', 'medishield-verify-list', 'of-somebody-else']);
    expect(await next.ask('/verify')!.text).toBe('/verify, new');
});

test.each(['/verify', '/verify/', '/verify?from=label', '/verify/?a=b'])('%s comes from the network, and without one from what is kept', async address => {
    const { stored, server, installed } = browser();
    const worker = await installed();
    server.answer = async () => new Response('a newer page');
    expect(await worker.ask(address)!.text).toBe('a newer page');
    // Not stored: its files belong to another version.
    expect(await stored.get('medishield-verify-files-v1')!.get('/verify')!.clone().text()).toBe('/verify of the server');
    server.answer = offline;
    expect(await worker.ask(address)!.text).toBe('/verify of the server');
});

test('a network that says nothing is given up after a few seconds, also in the middle of an answer', async () => {
    const { server, installed } = browser();
    const worker = await installed();
    vi.useFakeTimers();
    try {
        for (const answer of [never, async () => new Response(new ReadableStream({ start: body => body.enqueue(new TextEncoder().encode('half')) }))]) {
            server.answer = answer;
            const asked = worker.ask('/verify')!;
            await vi.advanceTimersByTimeAsync(4_000);
            expect(await asked.text).toBe('/verify of the server');
        }
    } finally {
        vi.useRealTimers();
    }
});

test('files that the browser has deleted are stored again after the page was fetched, without delaying it', async () => {
    const { stored, server, installed } = browser();
    const worker = await installed();
    for (const lost of [() => stored.clear(), () => stored.get('medishield-verify-files-v1')!.delete('/assets/verify-1.js')]) {
        lost();
        let finish!: () => void;
        const slow = new Promise<void>(done => {
            finish = done;
        });
        server.answer = async path => {
            await (path.startsWith('/assets/') && slow);
            return new Response(`${path} of the server`);
        };
        const asked = worker.ask('/verify')!;
        expect(await asked.text).toBe('/verify of the server');
        finish();
        await asked.done();
        server.answer = offline;
        expect(await worker.ask('/verify')!.text).toBe('/verify of the server');
        expect(await worker.ask('/assets/verify-1.js')!.text).toBe('/assets/verify-1.js of the server');
    }
});

test('files of another version are never stored in the place of deleted ones', async () => {
    const { stored, server, installed } = browser();
    const worker = await installed();
    stored.clear();
    server.asked.length = 0;
    // The browser refuses what does not have the hash.
    server.answer = path => server.asked.at(-1)![1]?.integrity ? offline() : Promise.resolve(new Response(`${path}, new`));
    const asked = worker.ask('/verify')!;
    expect(await asked.text).toBe('/verify, new');
    await asked.done();
    expect(server.asked.slice(1).map(([path, init]) => [path, init?.integrity])).toEqual(Object.entries(FILES));
    expect(stored.size).toBe(0);
});

test('while nothing is missing, no file is asked for again, and without a network none is tried', async () => {
    const { stored, server, installed } = browser();
    const worker = await installed();
    await worker.ask('/verify')!.done();
    expect(server.asked.map(([path]) => path)).toEqual(['/verify']);
    stored.clear();
    server.asked.length = 0;
    server.answer = offline;
    const asked = worker.ask('/verify')!;
    await expect(asked.text).rejects.toThrow();
    await asked.done();
    expect(server.asked).toHaveLength(1);
});

test('an answer of the server is passed on, whatever it is', async () => {
    const { server, installed } = browser();
    const worker = await installed();
    server.answer = async () => new Response('gone', { status: 404 });
    expect(await worker.ask('/verify')!.text).toBe('gone');
});

test('a file with the hash of its contents in its name is not asked for again', async () => {
    const { server, installed } = browser();
    const worker = await installed();
    expect(await worker.ask('/assets/verify-1.js')!.text).toBe('/assets/verify-1.js of the server');
    expect(server.asked).toEqual([]);
});

test('without its caches the page and its files still come from the network', async () => {
    const { caches, installed } = browser();
    const worker = await installed();
    caches.match = async () => {
        throw new DOMException('broken', 'UnknownError');
    };
    expect(await worker.ask('/verify')!.text).toBe('/verify of the server');
    expect(await worker.ask('/assets/verify-1.js')!.text).toBe('/assets/verify-1.js of the server');
});

test.each([
    '/', '/index.html', '/verify.html', '/verify-sw.js', '/verifying', '/verify/other', '/manifest.webmanifest', '/assets/index-1.js', '/assets/',
    '/api/v1/verify/scan', '/api/v1/verify/offline-bundle/', '/api/v1/auth/me', '/api/v1/medicines', 'https://example.com/verify', 'http://localhost:5173/verify',
])('%s is left alone', async address => {
    expect((await browser().installed()).ask(address)).toBeUndefined();
});

test.each(['POST', 'HEAD', 'PUT', 'DELETE'])('%s is left alone, for every path', async method => {
    const worker = await browser().installed();
    for (const path of ['/verify', '/assets/verify-1.js', LIST, '/api/v1/verify/scan', '/api/v1/verify/redeem']) {
        expect(worker.ask(path, { method })).toBeUndefined();
    }
});

test('the list comes from the network, only the last one is kept, and without a network it is given', async () => {
    const { stored, server, installed } = browser();
    const worker = await installed();
    for (const generatedAt of ['2026-12-20T08:00:00Z', '2026-12-21T08:00:00Z']) {
        server.answer = told({ ...bundle, generatedAt });
        const asked = worker.ask(LIST)!;
        expect(JSON.parse(await asked.text)).toMatchObject({ generatedAt });
        await asked.done();
    }
    expect([...stored.get('medishield-verify-list')!.keys()]).toEqual([LIST]);
    expect(server.asked.at(-1)).toEqual([LIST, { credentials: 'omit', redirect: 'error', signal: expect.any(AbortSignal) }]);
    server.answer = offline;
    expect(JSON.parse(await worker.ask(LIST)!.text)).toMatchObject({ generatedAt: '2026-12-21T08:00:00Z' });
});

test.each([
    ['damaged', told({ ...bundle, manufacturers: undefined })], ['a web page', async () => new Response('<html>')], ['cut', async () => new Response(JSON.stringify(bundle).slice(0, -3))],
    ['an error', async () => new Response(JSON.stringify(bundle), { status: 503 })], ['a part', async () => new Response(JSON.stringify(bundle), { status: 206 })],
])('a list that is %s is neither used nor stored', async (_, answer) => {
    const { stored, server, installed } = browser();
    const worker = await installed();
    server.answer = answer;
    // A network error has no body.
    expect(await worker.ask(LIST)!.text).toBe('');
    expect(stored.has('medishield-verify-list')).toBe(false);
    server.answer = told(bundle);
    await worker.ask(LIST)!.done();
    server.answer = answer;
    const asked = worker.ask(LIST)!;
    expect(JSON.parse(await asked.text)).toEqual(bundle);
    await asked.done();
    server.answer = offline;
    expect(JSON.parse(await worker.ask(LIST)!.text)).toEqual(bundle);
});

test('a list that comes too late is stored for the next time', async () => {
    const { server, installed } = browser();
    const worker = await installed();
    server.answer = told(bundle);
    await worker.ask(LIST)!.done();
    let settle!: (answer: Response) => void;
    server.answer = () => new Promise(done => {
        settle = done;
    });
    vi.useFakeTimers();
    const asked = worker.ask(LIST)!;
    await vi.advanceTimersByTimeAsync(4_000);
    vi.useRealTimers();
    expect(JSON.parse(await asked.text)).toEqual(bundle);
    const newer = { ...bundle, generatedAt: '2026-12-25T08:00:00Z' };
    settle(new Response(JSON.stringify(newer)));
    await asked.done();
    server.answer = offline;
    expect(JSON.parse(await worker.ask(LIST)!.text)).toEqual(newer);
});
