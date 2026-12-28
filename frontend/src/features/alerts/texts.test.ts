import { expect, test } from 'vitest';
import type { Schemas } from '../../api/client';
import { TEXTS } from '../../verify/texts';
import { DECISIONS, NO_PROOF, SCORE_NOTE, SEVERITIES, sentenceFor, shortFor, toldTheBuyer, whatWasDone } from './texts';

test.each<[string, Record<string, number>, string]>([
    ['R1', { already_used: 1 }, 'The right scratch code was entered once after its first use, not counting the device known to have used it first.'],
    ['R1', { already_used: 3 }, 'The right scratch code was entered 3 times after its first use, not counting the device known to have used it first.'],
    ['R2', { no_sale: 1 }, 'The right scratch code was entered once while no sale of this pack was recorded.'],
    ['R2', { no_sale: 2 }, 'The right scratch code was entered 2 times while no sale of this pack was recorded.'],
    ['R3', { wrong_codes: 3, hours: 24 }, 'A wrong scratch code was entered 3 times within 24 hours.'],
    ['R3', { wrong_codes: 1, hours: 1 }, 'A wrong scratch code was entered once within 1 hour.'],
    ['R4', { devices: 4 }, 'This pack was checked from 4 devices.'],
    ['R4', { devices: 1 }, 'This pack was checked from 1 device.'],
    ['R5', { scans: 6, minutes: 10 }, 'The label was scanned 6 times within 10 minutes.'],
    ['R5', { scans: 1, minutes: 1 }, 'The label was scanned once within 1 minute.'],
    ['R6', { scans_after_use: 1 }, 'After the scratch code was used, the label was scanned once, not by the device that had used the code.'],
    ['R6', { scans_after_use: 2 }, 'After the scratch code was used, the label was scanned 2 times, not by the device that had used the code.'],
    ['R7', { record_mismatches: 1 }, 'In 1 check, our record of this pack did not match the ledger or the label.'],
    ['R7', { record_mismatches: 5 }, 'In 5 checks, our record of this pack did not match the ledger or the label.'],
    // Said of the past: the score shown is that of the latest check, and it can be lower again.
    ['SCORE', {}, 'The anomaly score of this pack was above the limit that was set for it. A later check may have lowered it again.'],
])('%s with %o is one sentence with its numbers', (rule, evidence, words) => {
    expect(sentenceFor(rule, evidence)).toBe(words);
});

// A name that is spelt in another way here would leave out the number.
test('the API gives the numbers under the names that are read here', () => {
    const [source] = Object.values(import.meta.glob<string>('../../../../backend/app/detection/rules.py', { query: '?raw', import: 'default', eager: true }));
    const findings = [...source.matchAll(/Finding\("(R\d)", "\w+", \{(.*?)\}\)/g)];
    expect(findings.map(([, rule]) => rule)).toEqual(['R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7']);
    for (const [, rule, body] of findings) {
        const names = [...body.matchAll(/"(\w+)":/g)].map(([, name]) => name);
        const words = sentenceFor(rule, Object.fromEntries(names.map((name, at) => [name, 41 + at])));
        names.forEach((_, at) => expect(words).toContain(String(41 + at)));
    }
});

test('a rule or a number that this page does not know is said so, and nothing breaks', () => {
    expect(shortFor('R9')).toBe('Another reason (R9)');
    expect(sentenceFor('R9', { moons: 2 })).toBe('The server gave a reason that this page does not know: R9. Load the page again to get its newest version.');
    expect(sentenceFor('toString', {})).toContain('does not know');
    expect(sentenceFor('R3', { wrong_codes: 3 })).toBe('Several wrong codes.');
    expect(toldTheBuyer('NEW')).toBe('Another result (NEW)');
    expect(whatWasDone('LOOK', 'NONE')).toBe('Something else (LOOK)');
});

test.each([
    ['SCAN', 'NONE', 'Scanned the label'],
    ['REDEEM', 'RIGHT', 'Entered the right code'],
    ['REDEEM', 'WRONG', 'Entered a wrong code'],
    ['REDEEM', 'NONE', 'Entered a code, which was not compared'],
])('a check %s %s reads "%s"', (stage, codeResult, words) => {
    expect(whatWasDone(stage, codeResult)).toBe(words);
});

// The staff application must not load the buyer's page (verify/bundle.test.ts), so the names are
// there twice.
test('what the buyer was told has the words of the page of the buyer', () => {
    for (const [result, { title }] of Object.entries(TEXTS.results)) {
        expect(toldTheBuyer(result)).toBe(title);
    }
    expect(toldTheBuyer('READY')).toBe('Label found, code asked for');
});

test('the score is said to order only within one severity', () => {
    expect(SCORE_NOTE).toBe('The score was learned from simulated behaviour, not from real buyers. The list shows the most severe packs first, and among equally severe ones those with the highest score. The score proves nothing.');
});

test('no text calls a pack copied, fake or genuine', () => {
    const rules: Schemas['AlertOut']['rule'][] = ['R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7', 'SCORE'];
    const all = [
        ...rules.flatMap(rule => [shortFor(rule), sentenceFor(rule, { already_used: 2 })]),
        ...Object.values(SEVERITIES), NO_PROOF, SCORE_NOTE, ...Object.values(DECISIONS).flatMap(({ name, meaning }) => [name, meaning]),
    ].join(' ');
    expect(all).not.toMatch(/fake|genuine|counterfeit|copied|clone|is a copy/i);
});
