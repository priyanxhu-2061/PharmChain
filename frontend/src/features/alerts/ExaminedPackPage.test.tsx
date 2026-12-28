import { render, screen, within } from '@testing-library/react';
import { expect, test } from 'vitest';
import { App } from '../../App';
import { createQueryClient } from '../../api/queryClient';
import { type Answer, fakeApi, later, person, refusal } from '../../test/fakeApi';
import { alert, closedCase, examined, openCase, seenCheck } from '../../test/review';
import { code, organisations } from '../../test/trade';

const GET = `GET /alerts/${code(1)}`;

async function open(pack: object | Answer = {}, url = `/alerts/${code(1)}`) {
    window.history.replaceState(null, '', url);
    const answer = 'status' in pack ? pack as Answer : { status: 200, json: examined(pack) };
    const server = fakeApi({ 'GET /auth/me': person('REGULATOR'), [GET]: answer, 'GET /organisations': { status: 200, json: organisations() } });
    render(<App client={createQueryClient()}/>);
    await screen.findByRole('heading', { level: 1, name: 'Checks of a pack' });
    return server;
}
const part = async (name: string) => within(await screen.findByRole('region', { name }));

test('the page shows the pack, its sale and its use, and leads to its history and its batch', async () => {
    await open();
    const pack = await part('The pack');
    await pack.findByText('manufacturer company');
    expect(pack.getByText(/^pharmacy company/).textContent).toContain('2026-12-27');
    expect(pack.getByText('Demo Paracetamol 500 mg tablet')).toBeDefined();
    expect(pack.getByRole('link', { name: 'DEMO-001' }).getAttribute('href')).toBe('/batches/batch-1');
    expect(pack.getByRole('link', { name: 'Show where this pack has been' }).getAttribute('href')).toBe(`/packs/${code(1)}`);
});

test('a sale and a use that nobody confirmed are not claimed, nor that there was none', async () => {
    await open({ sale: null, usedAt: null });
    const pack = await part('The pack');
    expect(pack.getByText('No confirmed sale')).toBeDefined();
    expect(pack.getByText('No confirmed use')).toBeDefined();
});

test('every alert has its sentence, and the score its meaning, once', async () => {
    await open({ openAlerts: [
        alert({ evidence: { already_used: 2 }, firstSeenAt: '2026-12-26T10:42:00Z' }),
        alert({ rule: 'R3', severity: 'MEDIUM', evidence: { wrong_codes: 3, hours: 24 } }),
        alert({ rule: 'SCORE', severity: 'LOW', evidence: {} }),
    ] });
    const why = await part('Why it is listed');
    expect(why.getAllByRole('listitem')).toHaveLength(3);
    const [first, second] = why.getAllByRole('listitem').map(item => item.textContent);
    expect(first).toMatch(/High.*Code used again.*entered 2 times after its first use.*2026-12-26.*2026-12-28/);
    expect(second).toMatch(/Medium.*3 times within 24 hours/);
    expect(why.getByText('0.71')).toBeDefined();
    expect(why.getAllByText(/learned from simulated behaviour/)).toHaveLength(1);
    expect(why.getAllByText(/one browser at one address/)).toHaveLength(1);
    expect(why.getByText(/a reason to look, not a proof/)).toBeDefined();
});

test('a score that could not be worked out is not shown as a number', async () => {
    await open({ openAlerts: [alert({ anomalyScore: null })] });
    const why = await part('Why it is listed');
    expect(why.getByText('Not worked out')).toBeDefined();
});

test('a rule of a newer server does not break the page', async () => {
    await open({ openAlerts: [{ ...alert(), rule: 'R9', evidence: { moons: 2 } }], checks: [{ ...seenCheck(), stage: 'LOOK', result: 'NEW' }] });
    const why = await part('Why it is listed');
    expect(why.getByText(/reason that this page does not know: R9/)).toBeDefined();
    expect(screen.getAllByText('Something else (LOOK)')).not.toHaveLength(0);
});

test('without alerts the page says so, shows no score, and still allows a case', async () => {
    await open({ openAlerts: [] });
    const why = await part('Alerts');
    expect(why.getByText(/This pack has no open alerts/)).toBeDefined();
    expect(screen.queryByText(/simulated/)).toBeNull();
    expect(screen.getAllByText(/one browser at one address/)).toHaveLength(1);
    expect(screen.getByRole('button', { name: 'Open a case' })).toBeDefined();
});

test('after a closed case the page says since when the alerts are counted, and only then', async () => {
    const counted = 'Counted since the last case was closed.';
    await open({ cases: [closedCase()] });
    const why = await part('Why it is listed');
    const sentence = why.getByText(counted);
    expect(sentence.compareDocumentPosition(why.getByRole('list', { name: 'Open alerts' }))).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    for (const pack of [{ cases: [] }, { cases: [openCase()] }, { openAlerts: [], cases: [closedCase()] }]) {
        document.body.replaceChildren();
        await open(pack);
        await part('The pack');
        expect(screen.queryByText(counted)).toBeNull();
    }
});

test('the checks say when, which device, what was done, what the buyer was told, and the reference', async () => {
    await open();
    const [first, second] = within(await screen.findByRole('table', { name: 'Checks of this pack' })).getAllByRole('row').slice(1).map(row => row.textContent);
    for (const words of ['2026-12-28', 'Device B', 'Entered the right code', 'Code already used: possible copy', 'K7QM-2XPA']) {
        expect(first).toContain(words);
    }
    expect(second).toMatch(/Device A.*Registered pack: checks passed.*ABCD-2345/);
    expect(screen.queryByText(/There are older ones/)).toBeNull();
});

test('older checks are mentioned, and so is that there are none at all', async () => {
    await open({ moreChecks: true });
    await screen.findByText('Only the newest 2 checks are shown. There are older ones.');
    document.body.replaceChildren();
    await open({ checks: [], openAlerts: [] });
    await screen.findByText('No buyer has checked this pack yet.');
});

test('earlier cases show the decision, both people, the reason as plain text, and the alerts settled with them', async () => {
    const notes = '<b>two</b> scans\n<img src=x onerror=alert(1)>';
    await open({
        openAlerts: [], cases: [closedCase({ id: 'case-2', notes, openedBy: 'other@regulator.example' }), closedCase({ id: 'case-1' })],
        settledAlerts: [alert({ rule: 'R4', severity: 'MEDIUM', evidence: { devices: 4 }, caseId: 'case-2' }), alert({ rule: 'R7', evidence: { record_mismatches: 1 }, caseId: 'case-1' })],
    });
    const [second, first] = (await part('Earlier cases')).getAllByRole('article');
    const text = within(second).getByText(/<b>two<\/b>/);
    expect(text.textContent).toBe(notes);
    expect(text.className).toContain('whitespace-pre-line');
    expect(second.querySelector('b, img')).toBeNull();
    expect(second.textContent).toContain('No copy found');
    expect(second.textContent).toContain('other@regulator.example');
    expect(second.textContent).toContain('regulator@medishield.example (you)');
    expect(second.textContent).toContain('checked from 4 devices');
    expect(second.textContent).not.toContain('did not match');
    expect(first.textContent).toContain('did not match');
});

test('only a suspected copy leads to a recall of the batch, and nothing is asked by itself', async () => {
    const server = await open({ openAlerts: [], cases: [closedCase({ decision: 'SUSPECTED_COPY' })] });
    const link = await screen.findByRole('link', { name: 'Ask for a recall of batch DEMO-001' });
    expect(link.getAttribute('href')).toBe('/recalls');
    expect(server.calls.filter(({ method }) => method !== 'GET')).toEqual([]);
    document.body.replaceChildren();
    await open({ cases: [closedCase(), closedCase({ decision: 'SUSPECTED_COPY', id: 'case-0' })] });
    await screen.findByRole('region', { name: 'Earlier cases' });
    expect(screen.queryByRole('link', { name: /Ask for a recall/ })).toBeNull();
});

test('an open case is shown with its person, and can be closed but not opened again', async () => {
    await open({ cases: [openCase({ openedBy: 'other@regulator.example' })] });
    expect((await screen.findByText('A case is open')).closest('[role=status]')!.textContent).toMatch(/other@regulator\.example.*2026-12-28/);
    expect(screen.getByRole('button', { name: 'Close the case' })).toBeDefined();
    expect(screen.queryByRole('button', { name: 'Open a case' })).toBeNull();
});

test('a pack that is not on the ledger yet cannot have a case, and the page says why', async () => {
    await open({ onLedger: false, openAlerts: [] });
    await screen.findByText(/ledger has not confirmed this pack yet.*no case can be opened/i);
    expect(screen.queryByRole('button', { name: 'Open a case' })).toBeNull();
});

test('loading, a pack that is not known, and an address without a pack code', async () => {
    const read = later<Answer>();
    window.history.replaceState(null, '', `/alerts/${code(1)}`);
    fakeApi({ 'GET /auth/me': person('REGULATOR'), [GET]: () => read.promise, 'GET /organisations': { status: 200, json: [] } });
    render(<App client={createQueryClient()}/>);
    await screen.findByText('Loading');
    read.settle(refusal(404, 'NOT_FOUND'));
    await screen.findByText('This pack could not be read');
    expect(screen.queryByRole('button', { name: 'Open a case' })).toBeNull();
    document.body.replaceChildren();
    await open({}, '/alerts/nonsense');
    await screen.findByText('This is not a pack code');
});

test('a pack code in small letters is found, and stays out of the address in that form', async () => {
    await open({}, `/alerts/${code(1).toLowerCase()}`);
    await screen.findByRole('region', { name: 'The pack' });
    expect(window.location.pathname).toBe(`/alerts/${code(1)}`);
});
