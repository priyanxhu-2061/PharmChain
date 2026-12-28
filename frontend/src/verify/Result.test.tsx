import { render, screen } from '@testing-library/react';
import { expect, test } from 'vitest';
import type { Check } from './ask';
import { Result } from './Result';
import { check } from './testing';
import { TEXTS } from './texts';

const show = (answer: Check, more: { unanswered?: boolean; onAgain?: () => void } = {}) => {
    const { container } = render(<Result check={answer} sending={false} onLeave={() => {}} {...more}/>);
    return { text: container.textContent!, heading: screen.getByRole('heading', { level: 1 }), container };
};
// The approved table of the plan, written down here once more on purpose.
const TITLES: [Check['result'], string, RegExp][] = [
    ['NOT_REGISTERED', 'Not registered', /Do not use it\. Ask the pharmacy/],
    ['RECORD_MISMATCH', 'Record does not match', /Do not use it until it has been checked/],
    ['RECALLED', 'Recalled: do not use', /Return it to the pharmacy/],
    ['TRY_LATER', 'Too many wrong codes', /Wait one hour/],
    ['WRONG_CODE', 'Scratch code does not match', /Compare each letter/],
    ['NO_SALE', 'No sale recorded', /Ask the pharmacy to record the sale, then check again.*not used up/],
    ['ALREADY_CHECKED', 'You already checked this pack', /passed on this device/],
    ['ALREADY_USED', 'Code already used: possible copy', /not proof of a copy.*Do not use it until the pharmacy has checked/],
    ['WAITING', 'Not confirmed yet', /Ask again in a few minutes.*neither a pass nor a failure/],
    ['PASSED', 'Registered pack: checks passed', /registered/],
];
const LIMIT = 'This check is about the label. It cannot show what is inside the pack.';

test.each(TITLES)('%s has its title, an icon, its advice, the pack, reference, time and limit', (result, title, advice) => {
    const { text, heading, container } = show(check(result));
    expect(heading.textContent).toBe(title);
    expect(heading.parentElement!.querySelector('svg')).not.toBeNull();
    expect(text).toMatch(advice);
    for (const part of ['Demo Paracetamol', 'Paracetamol 500 mg tablet', 'DEMO-001', '31 Jan 2028', 'Himal Medicines', 'K7QM-2XPA', '27 Dec 2026', LIMIT]) {
        expect(text).toContain(part);
    }
    expect(container.querySelectorAll('h1')).toHaveLength(1);
});

test('without a pack and a reference, neither is mentioned', () => {
    const { text } = show(check('NOT_REGISTERED', { pack: null, reference: null }));
    expect(text).not.toMatch(/Batch|Reference|null/);
    expect(text).toContain(LIMIT);
});

test('the first use is told in local time, and nothing is said of a time that nobody knows', () => {
    const at = new Date(2026, 11, 24, 9, 5).toISOString();
    expect(show(check('ALREADY_USED', { firstUsedAt: at })).text).toContain('first used on 24 Dec 2026, 09:05');
    document.body.replaceChildren();
    expect(show(check('ALREADY_CHECKED', { firstUsedAt: at })).text).toContain('24 Dec 2026, 09:05');
    document.body.replaceChildren();
    const { text } = show(check('ALREADY_USED'));
    expect(text).not.toMatch(/first used|null|Invalid/);
    expect(text).toMatch(/not proof of a copy/);
});

test.each(['PASSED', 'ALREADY_CHECKED'] as const)('%s never comes first for an expired pack or one with an open recall request', result => {
    const title = TEXTS.results[result].title;
    const expired = show(check(result, { expired: true }));
    expect(expired.heading.textContent).toBe('Expired');
    expect(expired.text).toMatch(/31 Jan 2028.*Do not use/);
    expect(expired.text).toContain(title);
    expect(expired.container.querySelector('.text-good')).toBeNull();
    document.body.replaceChildren();

    const recall = show(check(result, { recallRequested: true }));
    expect(recall.heading.textContent).toBe('A recall of this batch is being examined');
    expect(recall.text).toContain(title);
    expect(recall.container.querySelector('.text-good')).toBeNull();
    document.body.replaceChildren();

    const both = show(check(result, { expired: true, recallRequested: true }));
    expect(both.heading.textContent).toBe('Expired');
    expect(both.text).toContain('A recall of this batch is being examined');
});

const UNUSUAL = 'Unusual activity was seen for this pack';

test('a pass with unusual activity has the remark as its heading, in amber, and the pass below', () => {
    const { heading, text, container } = show(check('PASSED', { unusualActivity: true }));
    expect(heading.textContent).toBe(UNUSUAL);
    expect(heading.className).toContain('text-warn-ink');
    // Its own icon, not the one of a recall request.
    const iconOf = (title: HTMLElement) => title.parentElement!.querySelector('svg')!.innerHTML;
    const icon = iconOf(heading);
    expect(text).toMatch(/does not prove.*opened or changed.*ask the pharmacy/);
    expect(screen.getByRole('heading', { level: 2 }).textContent).toBe('Registered pack: checks passed');
    expect(text).toContain('its code was not used before');
    expect(container.querySelector('.text-good')).toBeNull();
    // Told, so that it teaches nobody who copies packs.
    expect(text).not.toMatch(/wrong code|device|other phone|case|regulator|sale was/i);
    document.body.replaceChildren();
    expect(iconOf(show(check('PASSED', { recallRequested: true })).heading)).not.toBe(icon);
    document.body.replaceChildren();
    expect(show(check('PASSED')).text).not.toContain(UNUSUAL);
});

test.each([[{ expired: true }, 'Expired'], [{ recallRequested: true }, 'A recall of this batch is being examined']])(
    'with %j unusual activity is one more line', (more, first) => {
        const { heading, text, container } = show(check('PASSED', { ...more, unusualActivity: true }));
        expect(heading.textContent).toBe(first);
        expect(text).toContain(UNUSUAL);
        expect(text).toContain('Registered pack: checks passed');
        expect(container.querySelector('.text-good')).toBeNull();
    });

test.each(TITLES.map(([result]) => result).filter(result => !['PASSED', 'ALREADY_CHECKED'].includes(result)))(
    '%s keeps its title, with the notes on expiry and recall', result => {
        const { heading, text } = show(check(result, { expired: true, recallRequested: true }));
        expect(heading.textContent).toBe(TEXTS.results[result as keyof typeof TEXTS.results].title);
        expect(text).toContain('Expired');
        expect(text).toContain('A recall of this batch is being examined');
    });

test.each(['WAITING', 'NO_SALE', 'WRONG_CODE'] as const)('with %s the remarks come before the button', result => {
    const { container } = show(check(result, { expired: true, recallRequested: true }), { onAgain: () => {} });
    const [again] = screen.getAllByRole('button');
    for (const title of ['Expired', 'A recall of this batch is being examined']) {
        expect(screen.getByText(title).compareDocumentPosition(again) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    expect(container.querySelectorAll('button')).toHaveLength(2);
});

test('no text promises anything about the medicine', () => {
    const all: string[] = [];
    const collect = (value: unknown): void => {
        if (typeof value === 'string') {
            all.push(value);
        } else if (typeof value === 'function') {
            // Every one of them takes a text or a number, and one takes a list.
            all.push(value === TEXTS.code.wrongLetter ? value(['?']) : String(value('x')));
        } else if (typeof value === 'object' && value) {
            Object.values(value).forEach(collect);
        }
    };
    collect(TEXTS);
    expect(all.length).toBeGreaterThan(40);
    expect(all.filter(text => /\b(genuine|authentic|safe|real|operator|administrator|ledger)\b|[A-Z]_[A-Z]/i.test(text))).toEqual([]);
});
