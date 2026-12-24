import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import { App } from '../../App';
import { createQueryClient } from '../../api/queryClient';
import { fakeApi, person } from '../../test/fakeApi';
import { organisations, shipment } from '../../test/trade';

async function open(role: string, json: unknown = [shipment()], url = '/shipments') {
    window.history.replaceState(null, '', url);
    const server = fakeApi({
        'GET /auth/me': person(role), 'GET /shipments': { status: 200, json }, 'GET /organisations': { status: 200, json: organisations() },
    });
    render(<App client={createQueryClient()}/>);
    await screen.findByRole('heading', { name: 'Shipments' });
    return { server, user: userEvent.setup() };
}
const direction = (server: ReturnType<typeof fakeApi>) => new URLSearchParams(server.to('GET /shipments').at(-1)!.path.split('?')[1]).get('direction');
const tab = (name: string) => screen.getByRole('link', { name });

// Nobody may ship to a manufacturer, and a pharmacy ships to nobody.
test.each([['MANUFACTURER', 'out', 'Outgoing'], ['DISTRIBUTOR', 'in', 'Incoming'], ['PHARMACY', 'in', 'Incoming']])(
    'a %s starts with the shipments that it can have', async (role, wanted, name) => {
        const { server } = await open(role);
        await screen.findByRole('table');
        expect(direction(server)).toBe(wanted);
        expect(tab(name).getAttribute('aria-current')).toBe('page');
    });

test('the direction is in the address, so that "back" works', async () => {
    const { server, user } = await open('DISTRIBUTOR');
    await user.click(tab('Outgoing'));
    await waitFor(() => expect(direction(server)).toBe('out'));
    expect(window.location.search).toBe('?direction=out');
    expect(tab('Outgoing').getAttribute('aria-current')).toBe('page');
    expect(tab('Incoming').getAttribute('aria-current')).toBeNull();
    act(() => window.history.back());
    await waitFor(() => expect(tab('Incoming').getAttribute('aria-current')).toBe('page'));
});

test('the regulator sees all of them, without a direction', async () => {
    const { server } = await open('REGULATOR', [shipment()], '/shipments?direction=in');
    await screen.findByText('manufacturer company');
    expect(screen.getByText('distributor company')).toBeDefined();
    expect(direction(server)).toBeNull();
    expect(screen.queryByRole('link', { name: 'Incoming' })).toBeNull();
});

test('the state of each shipment is in words, waiting before everything else', async () => {
    const states = [{}, { status: 'ACCEPTED' }, { status: 'REJECTED' }, { status: 'CANCELLED' }, { pending: true }];
    await open('DISTRIBUTOR', states.map((state, at) => shipment({ id: `ship000${at}-1`, ...state })));
    await screen.findByRole('table');
    expect(screen.getAllByRole('row').slice(1).map(row => within(row).getAllByRole('cell')[1].textContent))
        .toEqual(['Open', 'Accepted', 'Rejected', 'Cancelled', 'Waiting for ledger']);
    expect(screen.getByRole('link', { name: 'ship0002' }).getAttribute('href')).toBe('/shipments/ship0002-1');
});

test('no shipments', async () => {
    await open('PHARMACY', []);
    await screen.findByText('No shipments to your organisation yet.');
});

test('an unknown direction in the address counts as the usual one', async () => {
    const { server } = await open('PHARMACY', [shipment()], '/shipments?direction=up');
    await screen.findByRole('table');
    expect(direction(server)).toBe('in');
    expect(tab('Incoming').getAttribute('aria-current')).toBe('page');
});
