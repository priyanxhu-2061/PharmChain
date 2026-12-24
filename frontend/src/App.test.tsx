import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test, vi } from 'vitest';
import { App } from './App';
import { createQueryClient } from './api/queryClient';
import { PAGES } from './pages';
import { fakeApi, person, refusal } from './test/fakeApi';

const NOTHING = { status: 200, json: [] };

function open(url: string, role = 'PHARMACY', more?: object) {
    window.history.replaceState(null, '', url);
    const server = fakeApi({
        'GET /auth/me': person(role, more), 'GET /medicines': NOTHING, 'GET /batches': NOTHING, 'GET /batches/1': refusal(404, 'NOT_FOUND'),
        'GET /units': NOTHING, 'GET /shipments': NOTHING, 'GET /shipments/1': refusal(404, 'NOT_FOUND'), 'GET /organisations': NOTHING,
        'GET /sales': NOTHING, 'GET /recalls': NOTHING, 'GET /recalls/1': refusal(404, 'NOT_FOUND'), 'GET /users': NOTHING,
    });
    render(<App client={createQueryClient()}/>);
    return { server, user: userEvent.setup() };
}
const menu = async () => within(await screen.findByRole('navigation')).getAllByRole('link').map(link => link.textContent);

const COMMON = ['Recalls', 'Pack history', 'Organisations'];
const MENUS: [string, string[]][] = [
    ['MANUFACTURER', ['Medicines', 'Batches', 'Stock', 'Shipments', ...COMMON]],
    ['DISTRIBUTOR', ['Stock', 'Shipments', ...COMMON]],
    ['PHARMACY', ['Stock', 'Shipments', 'Sales', ...COMMON]],
    ['REGULATOR', ['Batches', 'Stock', 'Shipments', ...COMMON]],
];

test.each(MENUS)('%s sees exactly its menu and starts on its first entry', async (role, entries) => {
    open('/', role);
    expect(await menu()).toEqual([...entries, 'Users']);
    await screen.findByRole('heading', { name: entries[0] });
    expect(screen.getByRole('link', { name: entries[0] }).getAttribute('aria-current')).toBe('page');
});

test.each(MENUS)('%s without admin rights has no Users entry and no Users page', async (role, entries) => {
    open('/users', role, { isAdmin: false });
    expect(await menu()).toEqual(entries);
    await screen.findByText('This page is not for your account');
});

test('every menu entry opens its page', async () => {
    const { user } = open('/', 'MANUFACTURER');
    for (const label of await menu()) {
        await user.click(screen.getByRole('link', { name: label! }));
        await screen.findByRole('heading', { name: label! });
    }
});

test('a page of another role is not shown, and the way back leads to the own first page', async () => {
    const { user } = open('/sales', 'DISTRIBUTOR');
    await screen.findByText('This page is not for your account');
    expect(screen.queryByRole('heading', { name: 'Sales' })).toBeNull();
    await user.click(screen.getByRole('link', { name: 'Go to your first page' }));
    await screen.findByRole('heading', { name: 'Stock' });
});

test.each([['/batches/1', 'Batches'], ['/shipments/1', 'Shipments'], ['/recalls/1', 'Recalls'], ['/packs/ABC', 'Pack history']])(
    '%s belongs to the menu entry %s', async (url, label) => {
        open(url, 'MANUFACTURER');
        await waitFor(() => expect(screen.getByRole('link', { name: label }).getAttribute('aria-current')).toBe('page'));
    });

test('a page that breaks shows a plain page without the cause, and a way back', async () => {
    // React reports the error to the console by itself.
    vi.spyOn(console, 'error').mockImplementation(() => {});
    const Broken = () => {
        throw new Error('internal detail');
    };
    window.history.replaceState(null, '', '/stock');
    fakeApi({ 'GET /auth/me': person('PHARMACY') });
    render(<App client={createQueryClient()} pages={PAGES.map(page => ({ ...page, view: <Broken/> }))}/>);
    await screen.findByRole('heading', { name: 'This page could not be shown' });
    expect(document.body.textContent).not.toMatch(/internal detail| at |App\.test/);
    expect(screen.getByRole('link', { name: 'Start again' }).getAttribute('href')).toBe('/');
});

test('an unknown address says so', async () => {
    open('/no-such-page');
    await screen.findByText('This page does not exist');
});

test('on a small screen the menu opens as a drawer and closes after a choice', async () => {
    const { user } = open('/', 'PHARMACY');
    await user.click(await screen.findByRole('button', { name: 'Open menu' }));
    const drawer = screen.getByRole('dialog', { name: 'Menu' });
    await user.click(within(drawer).getByRole('link', { name: 'Sales' }));
    await screen.findByRole('heading', { name: 'Sales' });
    expect(screen.queryByRole('dialog')).toBeNull();

    // A window made wide while the drawer is open must not stay blocked behind it.
    await user.click(screen.getByRole('button', { name: 'Open menu' }));
    act(() => {
        window.innerWidth = 1024;
        window.dispatchEvent(new Event('resize'));
    });
    expect(screen.queryByRole('dialog')).toBeNull();
});

test.each(['/verify', '/verify/'])('%s is open without sign-in and leaves the label in the address alone', path => {
    const { server } = open(`${path}#secret-of-a-label`);
    expect(screen.getByRole('heading', { name: 'Checking packs is not available yet' })).toBeDefined();
    expect(server.calls).toEqual([]);
    expect(document.documentElement.innerHTML).not.toContain('secret-of-a-label');
    expect(window.history.state).toBeNull();
    expect(window.location.hash).toBe('#secret-of-a-label');
});
