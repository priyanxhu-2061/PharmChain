import { expect, test, vi } from 'vitest';
import { fakeApi, noConnection } from '../../test/fakeApi';
import { startOffline } from './start';
import { bundle } from './testing';

const BUNDLE = 'GET /verify/offline-bundle';

function browser(register: () => Promise<unknown>, controlled: boolean) {
    const serviceWorker = Object.assign(new EventTarget(), { controller: controlled ? {} : null, register: vi.fn(register) });
    vi.stubGlobal('navigator', { serviceWorker });
    return { serviceWorker, server: fakeApi({ [BUNDLE]: { status: 200, json: bundle } }) };
}

test('registers for the page of the buyer only, and then renews the list', async () => {
    const { serviceWorker, server } = browser(async () => ({}), true);
    await startOffline();
    expect(serviceWorker.register.mock.calls).toEqual([['/verify-sw.js', { scope: '/verify' }]]);
    expect(server.calls).toHaveLength(1);
});

test('on the first visit it asks for the list once the service worker can keep it', async () => {
    const { serviceWorker, server } = browser(async () => ({}), false);
    const started = startOffline();
    await new Promise(done => setTimeout(done));
    expect(server.calls).toEqual([]);
    serviceWorker.dispatchEvent(new Event('controllerchange'));
    await started;
    expect(server.calls).toHaveLength(1);
});

test('a browser that refuses, for example because of the certificate, asks for nothing and says nothing', async () => {
    const { server } = browser(() => Promise.reject(new DOMException('An SSL certificate error occurred', 'SecurityError')), false);
    await startOffline();
    expect(server.calls).toEqual([]);
    vi.stubGlobal('navigator', {});
    await startOffline();
    expect(server.calls).toEqual([]);
});

test('a list that cannot be had changes nothing', async () => {
    browser(async () => ({}), true).server.answers[BUNDLE] = noConnection;
    await startOffline();
});
