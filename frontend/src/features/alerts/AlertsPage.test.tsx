import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import { App } from '../../App';
import { createQueryClient } from '../../api/queryClient';
import { type Answer, fakeApi, later, noConnection, person, refusal, signedOut } from '../../test/fakeApi';
import { alerted, examined } from '../../test/review';
import { code, organisations } from '../../test/trade';

const FIND = 'GET /checks/K7QM2XPA';
const found = (more = {}): Answer => ({ status: 200, json: { unitCode: code(1), packKnown: true, checkedAt: '2026-12-28T10:42:00Z', result: 'ALREADY_USED', ...more } });

function open(answers: Parameters<typeof fakeApi>[0] = {}, role = 'REGULATOR') {
    window.history.replaceState(null, '', '/alerts');
    const server = fakeApi({
        'GET /auth/me': person(role), 'GET /alerts': { status: 200, json: [] }, [`GET /alerts/${code(1)}`]: { status: 200, json: examined() },
        'GET /organisations': { status: 200, json: organisations() }, ...answers,
    });
    render(<App client={createQueryClient()}/>);
    return { server, user: userEvent.setup() };
}
const field = () => screen.findByLabelText('Reference of a check');

test('the list says that it is being read, and then that there is nothing', async () => {
    const read = later<Answer>();
    open({ 'GET /alerts': () => read.promise });
    await screen.findByText('Loading');
    read.settle({ status: 200, json: [] });
    await screen.findByText('No alerts.');
});

test('a pack is listed with its severity in words, what it is, every reason, the time and an open case', async () => {
    open({ 'GET /alerts': { status: 200, json: [
        alerted(2, { severity: 'MEDIUM', rules: ['R3', 'SCORE'], caseOpen: true }), alerted(1), alerted(3, { severity: 'LOW', rules: ['R5'] }),
    ] } });
    const rows = within(await screen.findByRole('table', { name: 'Packs with alerts' })).getAllByRole('row').slice(1);
    // As the API orders them.
    expect(rows.map(row => within(row).getByRole('link').textContent)).toEqual([code(2), code(1), code(3)]);
    const [medium, high, low] = rows.map(row => row.textContent!);
    for (const part of ['Medium', 'Demo Paracetamol 500 mg', 'DEMO-001', 'Several wrong codes', 'Unusual pattern of checks', 'Case open', '2026-12-28']) {
        expect(medium).toContain(part);
    }
    expect(high).toContain('High');
    expect(high).toContain('Code used again');
    expect(high).not.toContain('Case open');
    expect(low).toContain('Low');
    for (const row of rows) {
        expect(row.querySelector('svg')).not.toBeNull();
    }
    expect(within(rows[1]).getByRole('link').getAttribute('href')).toBe(`/alerts/${code(1)}`);
});

test('a rule of a newer server does not break the list', async () => {
    open({ 'GET /alerts': { status: 200, json: [{ ...alerted(1), rules: ['R9'], severity: 'URGENT' }] } });
    expect(await screen.findAllByText('Another reason (R9)')).not.toHaveLength(0);
    expect(screen.getAllByText('URGENT')).not.toHaveLength(0);
});

test('a refusal is explained, and a lost session opens the window for signing in', async () => {
    const { server, user } = open({ 'GET /alerts': refusal(403, 'FORBIDDEN') });
    await screen.findByText('Your account may not do this.');
    server.answers['GET /alerts'] = signedOut;
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    await screen.findByRole('dialog', { name: 'Your session has ended' });
});

test.each(['MANUFACTURER', 'DISTRIBUTOR', 'PHARMACY'])('a %s has neither page', async role => {
    const { server } = open({}, role);
    await screen.findByText('This page is not for your account');
    expect(screen.queryByRole('link', { name: 'Alerts' })).toBeNull();
    expect(screen.queryByRole('link', { name: 'Cases' })).toBeNull();
    expect(server.to('GET /alerts')).toHaveLength(0);
});

test.each(['k7qm-2xpa', ' K7QM 2XPA ', 'k7qm2xpa'])('the reference "%s" leads to the pack', async typed => {
    const { user } = open({ [FIND]: found() });
    await user.type(await field(), `${typed}{Enter}`);
    await screen.findByRole('heading', { name: 'Checks of a pack' });
    expect(window.location.pathname).toBe(`/alerts/${code(1)}`);
});

test.each([['', 'Enter a reference.'], ['K7QM2XP', /has 8 letters and digits/], ['K7QM2XP0', /has 8 letters and digits/], ['../users', /has 8 letters and digits/]])(
    '"%s" is no reference, and nothing is asked', async (typed, words) => {
        const { server, user } = open();
        await user.type(await field(), `${typed}{Enter}`);
        await screen.findByText(words);
        expect(document.activeElement).toBe(await field());
        expect(server.calls.filter(({ path }) => path.startsWith('/checks'))).toHaveLength(0);
    });

test('a reference that nobody has, a pack that is not ours, and no answer each have their own words', async () => {
    const { server, user } = open({ [FIND]: refusal(404, 'NOT_FOUND') });
    await user.type(await field(), 'K7QM-2XPA{Enter}');
    await screen.findByText('No check has this reference');

    server.answers[FIND] = found({ packKnown: false, result: 'NOT_REGISTERED', unitCode: 'GONE' });
    await user.click(screen.getByRole('button', { name: 'Find the check' }));
    const notice = (await screen.findByText('The pack of this check is not known to us')).closest('[role=status]')!;
    expect(notice.textContent).toContain('GONE');
    expect(notice.textContent).toContain('Not registered');
    expect(within(notice as HTMLElement).queryByRole('link')).toBeNull();

    server.answers[FIND] = noConnection;
    await user.click(screen.getByRole('button', { name: 'Find the check' }));
    await screen.findByText('The check could not be looked up');
    expect(window.location.pathname).toBe('/alerts');
    server.answers[FIND] = found();
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(window.location.pathname).toBe(`/alerts/${code(1)}`));
});
