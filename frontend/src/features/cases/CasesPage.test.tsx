import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import { App } from '../../App';
import { createQueryClient } from '../../api/queryClient';
import { type Answer, fakeApi, later, person, refusal } from '../../test/fakeApi';
import { closedCase, openCase } from '../../test/review';
import { code } from '../../test/trade';

const LIST = 'GET /investigations';
function open(answer: Parameters<typeof fakeApi>[0][string], url = '/cases') {
    window.history.replaceState(null, '', url);
    const server = fakeApi({ 'GET /auth/me': person('REGULATOR'), [LIST]: answer });
    render(<App client={createQueryClient()}/>);
    return { server, user: userEvent.setup() };
}

test('cases are listed with their pack, state or decision, people and times, but without the reason', async () => {
    open({ status: 200, json: [openCase({ openedBy: 'other@regulator.example' }), closedCase({ id: 'case-0', decision: 'SUSPECTED_COPY' })] });
    const [first, second] = within(await screen.findByRole('table', { name: 'Cases' })).getAllByRole('row').slice(1);
    expect(within(first).getByRole('link').getAttribute('href')).toBe(`/alerts/${code(1)}`);
    expect(first.textContent).toMatch(/Demo Paracetamol.*DEMO-001.*Open.*other@regulator\.example.*2026-12-28/);
    expect(second.textContent).toMatch(/Suspected copy.*regulator@medishield\.example \(you\)/);
    expect(second.textContent).not.toContain('scanned it twice');
});

test('the list can be limited to open or closed cases by its address', async () => {
    const { server, user } = open({ status: 200, json: [] });
    await screen.findByText('No cases yet.');
    await user.click(screen.getByRole('link', { name: 'Open' }));
    await screen.findByText('No open cases.');
    expect(server.to(LIST).at(-1)!.path).toContain('status=OPEN');
    expect(screen.getByRole('link', { name: 'Open' }).getAttribute('aria-current')).toBe('page');
    await user.click(screen.getByRole('link', { name: 'Closed' }));
    await screen.findByText('No closed cases.');
    expect(server.to(LIST).at(-1)!.path).toContain('status=CLOSED');
});

test('an unknown status in the address counts as none', async () => {
    const { server } = open({ status: 200, json: [] }, '/cases?status=odd');
    await screen.findByText('No cases yet.');
    expect(server.to(LIST)[0].path).not.toContain('status');
});

test('loading, and a refusal', async () => {
    const read = later<Answer>();
    open(() => read.promise);
    await screen.findByText('Loading');
    read.settle(refusal(403, 'FORBIDDEN'));
    await screen.findByText('Your account may not do this.');
});
