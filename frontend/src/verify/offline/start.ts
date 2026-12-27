import { askBundle } from './bundle';

// Lets the page open without a connection, and renews the list for the limited check. Everything
// else works without it. So a browser that refuses, as Chromium does while it does not trust the
// certificate, says nothing.
export async function startOffline(): Promise<void> {
    try {
        const { serviceWorker } = navigator;
        await serviceWorker.register('/verify-sw.js', { scope: '/verify' });
        // On the first visit it takes the page over a moment later. Only then can it keep the list.
        if (!serviceWorker.controller) {
            await new Promise(done => serviceWorker.addEventListener('controllerchange', done, { once: true }));
        }
        await askBundle(30_000);
    } catch {
        // As above.
    }
}
