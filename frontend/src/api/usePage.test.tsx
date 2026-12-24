import { QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor } from '@testing-library/react';
import { createBrowserRouter, RouterProvider } from 'react-router';
import { expect, test } from 'vitest';
import { fakeApi, refusal } from '../test/fakeApi';
import { createQueryClient } from './queryClient';
import { type List, usePage } from './usePage';

let list: List<number>;

function TestPage() {
    list = usePage<number>('/shipments', { direction: 'incoming', status: '' });
    return <p>{list.loading ? 'loading' : `${list.rows?.length ?? 'no'} rows`}</p>;
}

function open(url: string) {
    window.history.replaceState(null, '', url);
    const router = createBrowserRouter([{ path: '*', element: <TestPage/> }]);
    render(<QueryClientProvider client={createQueryClient()}><RouterProvider router={router}/></QueryClientProvider>);
}
const rows = (count: number) => ({ status: 200, json: Array.from({ length: count }, (_, index) => index) });

test('asks for 51 rows, shows 50, and knows that there is a next page', async () => {
    const server = fakeApi({ 'GET /shipments': rows(51) });
    open('/shipments');
    await screen.findByText('50 rows');
    expect(list).toMatchObject({ page: 1, hasNext: true });
    // The empty filter is left out: the API refuses some empty values.
    expect(server.calls[0].path).toBe('/shipments?direction=incoming&limit=51&offset=0');

    server.answers['GET /shipments'] = rows(50);
    await act(async () => list.goTo(2));
    await screen.findByText('50 rows');
    expect(list).toMatchObject({ page: 2, hasNext: false });
    expect(server.calls[1].path).toBe('/shipments?direction=incoming&limit=51&offset=50');
    expect(window.location.search).toBe('?page=2');
});

test('filters are read from the URL and written to it, and a new filter starts at page 1', async () => {
    const server = fakeApi({ 'GET /shipments': rows(3) });
    open('/shipments?direction=outgoing&page=3');
    await screen.findByText('3 rows');
    expect(list).toMatchObject({ page: 3, filters: { direction: 'outgoing', status: '' } });

    await act(async () => list.setFilter('status', ' OPEN '));
    await waitFor(() => expect(server.calls).toHaveLength(2));
    expect(server.calls[1].path).toBe('/shipments?direction=outgoing&status=OPEN&limit=51&offset=0');
    // A filter at its usual value needs no place in the URL.
    await act(async () => list.setFilter('direction', 'incoming'));
    expect(new URLSearchParams(window.location.search).toString()).toBe('status=+OPEN+');
});

test('several filters can change at once, together or one after the other', async () => {
    const server = fakeApi({ 'GET /shipments': rows(3) });
    open('/shipments?page=2');
    await screen.findByText('3 rows');
    await act(async () => list.setFilters({ direction: 'outgoing', status: 'OPEN' }));
    expect(server.calls.at(-1)!.path).toBe('/shipments?direction=outgoing&status=OPEN&limit=51&offset=0');
    await act(async () => {
        list.setFilter('direction', 'incoming');
        list.setFilter('status', 'CANCELLED');
    });
    expect(server.calls.at(-1)!.path).toBe('/shipments?direction=incoming&status=CANCELLED&limit=51&offset=0');
    // The browser's back button is followed, not what was set last.
    await act(async () => list.goTo(2));
    await act(async () => {
        window.history.back();
        await new Promise(done => window.addEventListener('popstate', done, { once: true }));
    });
    await act(async () => list.setFilter('direction', 'outgoing'));
    expect(new URLSearchParams(window.location.search).toString()).toBe('status=CANCELLED&direction=outgoing');
});

test('the last page that the API can give is still asked for', async () => {
    const server = fakeApi({ 'GET /shipments': rows(0) });
    open('/shipments?page=20001');
    await screen.findByText('0 rows');
    expect(server.calls[0].path).toContain('offset=1000000');
});

// The API refuses an offset above 1,000,000.
test.each(['0', '-1', '1.5', 'x', '20002', '99999999999999999999'])('page=%s in the URL is page 1', async page => {
    fakeApi({ 'GET /shipments': rows(0) });
    open(`/shipments?page=${page}`);
    await screen.findByText('0 rows');
    expect(list.page).toBe(1);
});

test('gives the error at once, and reads again when asked', async () => {
    const server = fakeApi({ 'GET /shipments': refusal(503, 'DATABASE_UNAVAILABLE') });
    open('/shipments');
    await screen.findByText('no rows');
    expect(list.error).toMatchObject({ code: 'DATABASE_UNAVAILABLE' });
    expect(server.calls).toHaveLength(1);
    server.answers['GET /shipments'] = rows(2);
    await act(async () => list.reload());
    await screen.findByText('2 rows');
    expect(list.error).toBeNull();
});
