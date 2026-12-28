// The test function of all specs: people who sign in, each in a browser context of their own, and
// a watch on the browser's console.
import { type Browser, type BrowserContext, type ConsoleMessage, expect, type Page, test as base } from '@playwright/test';
import { accountOf, quietly, type Role } from './accounts';
import { removeCamera, writeCamera } from './camera';
import { type Hand, mouse } from './hand';

interface Office {
    // Signs someone in through the form and gives their page.
    enter(role: Role, hand?: Hand): Promise<Page>;
    // A page where nobody is signed in, with a storage of its own: another device.
    outside(from?: Browser): Promise<Page>;
    // Another browser, for what can only be set when it starts: a picture for its camera (see
    // camera.ts), or a switch.
    start(options: { picture?: string; args?: string[] }): Promise<Browser>;
    // One write that the server will refuse. The browser logs it as an error.
    willRefuse(path: string, status: number): void;
    // From now on requests may fail for want of a connection.
    willLoseConnection(): void;
}

// The page asks who is signed in before it shows the form, and the answer is 401.
const isFirstQuestion = (path: string, status: number) => path === '/api/v1/auth/me' && status === 401;
// Chromium registers no service worker while it does not trust the certificate. It writes this itself,
// so the page of the buyer cannot prevent it. On a busy computer it sometimes calls the error unknown.
// On any other page it would still be a fault.
const isRefusedWorker = (message: ConsoleMessage) =>
    /^An (SSL certificate|unknown) error occurred when fetching the script\.$/.test(message.text()) && new URL(message.page()?.url() || 'about:blank').pathname === '/verify';

const NO_CONNECTION = 'Failed to load resource: net::ERR_INTERNET_DISCONNECTED';

export const test = base.extend<{ office: Office }>({
    office: async ({ browser, playwright, launchOptions }, use) => {
        const contexts: BrowserContext[] = [];
        const browsers: Browser[] = [];
        const folders: string[] = [];
        let connected = true;
        const faults: string[] = [];
        const refusals: string[] = [];

        async function open(from = browser) {
            // The options of playwright.config.ts apply to this too.
            const context = await from.newContext();
            contexts.push(context);
            context.on('weberror', error => faults.push(`error in a page: ${error.error().name}`));
            context.on('console', message => {
                const kind = message.type();
                if (kind !== 'error' && kind !== 'warning') {
                    return;
                }
                const path = new URL(message.location().url || 'about:blank').pathname;
                const status = Number(/^Failed to load resource: the server responded with a status of (\d+)/.exec(message.text())?.[1]);
                const expected = refusals.indexOf(`${path} ${status}`);
                if (expected >= 0) {
                    refusals.splice(expected, 1);
                } else if (!isFirstQuestion(path, status) && !isRefusedWorker(message) && (connected || message.text() !== NO_CONNECTION)) {
                    // Not the text: nobody knows what it would hold.
                    faults.push(`${kind} in the console, from ${path}${status ? `, status ${status}` : ''}`);
                }
            });
            return context.newPage();
        }

        await use({
            outside: open,
            async start({ picture, args = [] }) {
                // The first answers the browser's question for the camera with yes.
                const camera = picture === undefined ? [] : ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream',
                    `--use-file-for-fake-video-capture=${await writeCamera(picture, folders)}`];
                const started = await playwright.chromium.launch({ ...launchOptions, args: [...args, ...camera] });
                browsers.push(started);
                return started;
            },
            willRefuse: (path, status) => void refusals.push(`${path} ${status}`),
            willLoseConnection: () => void (connected = false),
            async enter(role, hand = mouse) {
                const { email, password } = accountOf(role);
                const page = await open();
                await page.goto('/');
                await hand.write(page.getByLabel('Email address'), email);
                await quietly(`sign in as ${email}`, async () => {
                    await hand.write(page.getByLabel('Password'), password);
                    await hand.press(page.getByRole('button', { name: 'Sign in' }));
                    await expect(page.getByRole('navigation', { name: 'Pages' })).toBeVisible();
                });
                return page;
            },
        });
        // Also after a test that failed. The pictures go last, and whatever happens before.
        await Promise.allSettled(contexts.map(context => context.close()));
        await Promise.allSettled(browsers.map(each => each.close()));
        await removeCamera(folders);
        expect(faults, 'errors in the browser console').toEqual([]);
    },
});
export { expect };
