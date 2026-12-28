// The service worker of the page of the buyer: opens the page without a connection, and keeps the last
// list for the limited check. It is built into /verify-sw.js by build.ts. Its scope, /verify, also
// covers paths such as /verifying and /verify-sw.js, so it looks at each path itself.
//
// It answers only for its own files, the page and the list. It never stores an answer but the files of
// its own version, checked by their hashes, and a list that is complete.
/// <reference lib="webworker" />
import { BUNDLE_PATH, readBundle } from './bundle';

declare const self: ServiceWorkerGlobalScope;
// Put in by the build: the hash of each file, by its path, and a name for this version.
declare const FILES: Record<string, string>;
declare const VERSION: string;

const OURS = 'medishield-verify-';
const LIST_CACHE = `${OURS}list`;
const FILES_CACHE = `${OURS}files-${VERSION}`;
const PAGE = '/verify';
// How long the network has before what is kept is used.
const LIMIT_MS = 4_000;
// How long a new list may take to be stored for the next time. While the worker waits for it, no other
// version can take its place.
const LIST_LIMIT_MS = 30_000;
// The same for its files.
const FILES_LIMIT_MS = 120_000;

// All files or none: if one cannot be had, or has other contents because the server was updated in the
// meantime, the browser drops this version, keeps the old one and tries again later.
async function keepFiles() {
    const signal = AbortSignal.timeout(FILES_LIMIT_MS);
    const answers = await Promise.all(Object.entries(FILES).map(async ([path, integrity]) => {
        const answer = await fetch(path, { integrity, redirect: 'error', credentials: 'omit', signal });
        if (answer.status !== 200) {
            throw new Error(`${path}: ${answer.status}`);
        }
        return [path, answer] as const;
    }));
    const cache = await caches.open(FILES_CACHE);
    await Promise.all(answers.map(([path, answer]) => cache.put(path, answer)));
}

// The browser starts a new version only when no page is open that uses the old one.
async function takeOver() {
    const old = (await caches.keys()).filter(name => name.startsWith(OURS) && name !== FILES_CACHE && name !== LIST_CACHE);
    await Promise.all(old.map(name => caches.delete(name)));
    await self.clients.claim();
}

// Storage that fails must not take the page away from a buyer who has a connection.
const kept = (cacheName: string, path: string) =>
    caches.match(path, { cacheName, ignoreVary: true }).catch(() => undefined);

// A browser can delete the caches and leave the worker. Its hashes let it store its own version only.
async function keepMissingFiles() {
    const files = await Promise.all(Object.keys(FILES).map(path => kept(FILES_CACHE, path)));
    if (files.includes(undefined)) {
        await keepFiles();
    }
}

// The answer, or undefined if it fails or takes too long.
async function soon(answer: Promise<Response | undefined>): Promise<Response | undefined> {
    const limit = new Promise<undefined>(done => {
        setTimeout(done, LIMIT_MS);
    });
    return Promise.race([answer.catch(() => undefined), limit]);
}

// With its whole body, because that can stop halfway.
async function whole(request: Request): Promise<Response> {
    const answer = await fetch(request);
    await answer.clone().arrayBuffer();
    return answer;
}

// The newest page, whose files the server has. It is not stored, because those are not kept here.
async function page(asked: Promise<Response>): Promise<Response> {
    const stored = await kept(FILES_CACHE, PAGE);
    return stored ? await soon(asked) ?? stored : asked;
}

async function file(request: Request, path: string): Promise<Response> {
    return await kept(FILES_CACHE, path) ?? fetch(request);
}

// Undefined if the server gives no complete list.
async function newList(): Promise<Response | undefined> {
    const answer = await fetch(BUNDLE_PATH, { credentials: 'omit', redirect: 'error', signal: AbortSignal.timeout(LIST_LIMIT_MS) });
    if (answer.status !== 200 || !readBundle(await answer.clone().text())) {
        return undefined;
    }
    const copy = answer.clone();
    await caches.open(LIST_CACHE).then(cache => cache.put(BUNDLE_PATH, copy)).catch(() => undefined);
    return answer;
}

async function list(asked: Promise<Response | undefined>): Promise<Response> {
    const stored = await kept(LIST_CACHE, BUNDLE_PATH);
    return (stored ? await soon(asked) ?? stored : await asked) ?? Response.error();
}

self.addEventListener('install', event => event.waitUntil(keepFiles()));
self.addEventListener('activate', event => event.waitUntil(takeOver()));
self.addEventListener('fetch', event => {
    const { request } = event;
    const { origin, pathname } = new URL(request.url);
    if (request.method !== 'GET' || origin !== self.location.origin) {
        return;
    }
    if (pathname === PAGE || pathname === `${PAGE}/`) {
        const asked = whole(request);
        event.respondWith(page(asked));
        // After the page, which does not wait for it.
        event.waitUntil(soon(asked).then(answer => answer && keepMissingFiles()).catch(() => undefined));
    } else if (pathname === BUNDLE_PATH) {
        const asked = newList();
        // One that comes too late for this answer is still stored.
        event.waitUntil(asked.catch(() => undefined));
        event.respondWith(list(asked));
    } else if (Object.hasOwn(FILES, pathname)) {
        event.respondWith(file(request, pathname));
    }
});
