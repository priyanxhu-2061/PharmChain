// Every word that the regulator reads for what the API only gives a code for: severities, rules, what
// was done at a check, what the buyer was told, and decisions. An alert says what was seen. No text
// here calls a pack copied, fake or genuine: only a person decides, and then "suspected".
import type { Schemas } from '../../api/client';

type Alert = Schemas['AlertOut'];
type Check = Schemas['PackCheckOut'];
export type Decision = NonNullable<Schemas['CaseOut']['decision']>;

// A newer server may know more codes than this page. So the code is looked up as any text.
const lookUp = <T>(table: Record<string, T>, code: string): T | undefined => Object.hasOwn(table, code) ? table[code] : undefined;

const count = (number: number, one: string) => `${number} ${one}${number === 1 ? '' : 's'}`;
const times = (number: number) => number === 1 ? 'once' : `${number} times`;

export const SEVERITIES: Record<Alert['severity'], string> = { HIGH: 'High', MEDIUM: 'Medium', LOW: 'Low' };

// "evidence" names the numbers of a rule, as judge() in backend/app/detection/rules.py does. The
// sentence gets them in this order.
interface RuleText {
    short: string;
    evidence: string[];
    sentence: (...numbers: number[]) => string;
}
const RULES: Record<Alert['rule'], RuleText> = {
    R1: {
        short: 'Code used again', evidence: ['already_used'],
        // The device of the first use is not known if only the ledger has that use.
        sentence: used => `The right scratch code was entered ${times(used)} after its first use, not counting the device known to have used it first.`,
    },
    R2: {
        short: 'Code used without a sale', evidence: ['no_sale'],
        sentence: entered => `The right scratch code was entered ${times(entered)} while no sale of this pack was recorded.`,
    },
    R3: {
        short: 'Several wrong codes', evidence: ['wrong_codes', 'hours'],
        sentence: (wrong, hours) => `A wrong scratch code was entered ${times(wrong)} within ${count(hours, 'hour')}.`,
    },
    R4: {
        short: 'Many devices', evidence: ['devices'],
        sentence: devices => `This pack was checked from ${count(devices, 'device')}.`,
    },
    R5: {
        short: 'Many scans in a short time', evidence: ['scans', 'minutes'],
        sentence: (scans, minutes) => `The label was scanned ${times(scans)} within ${count(minutes, 'minute')}.`,
    },
    R6: {
        short: 'Label scanned elsewhere after use', evidence: ['scans_after_use'],
        sentence: scans => `After the scratch code was used, the label was scanned ${times(scans)}, not by the device that had used the code.`,
    },
    R7: {
        short: 'Records do not match', evidence: ['record_mismatches'],
        sentence: checks => `In ${count(checks, 'check')}, our record of this pack did not match the ledger or the label.`,
    },
    SCORE: {
        short: 'Unusual pattern of checks', evidence: [],
        // The alert stays, but the page shows the score of the latest check.
        sentence: () => 'The anomaly score of this pack was above the limit that was set for it. A later check may have lowered it again.',
    },
};

export const shortFor = (rule: string) => lookUp(RULES, rule)?.short ?? `Another reason (${rule})`;

export function sentenceFor(rule: string, evidence: Record<string, number>): string {
    const text = lookUp(RULES, rule);
    if (!text) {
        return `The server gave a reason that this page does not know: ${rule}. Load the page again to get its newest version.`;
    }
    const numbers = text.evidence.map(name => evidence[name]);
    // Never "undefined times".
    return numbers.every(number => typeof number === 'number') ? text.sentence(...numbers) : `${text.short}.`;
}

export const SCORE_NOTE = 'The score was learned from simulated behaviour, not from real buyers. The list shows the most severe packs first, and among equally severe ones those with the highest score. The score proves nothing.';
export const NO_PROOF = 'An alert is a reason to look, not a proof. A device is one browser at one address, so one person can have several.';
export const SINCE_CASE = 'Counted since the last case was closed.';

const DONE: Record<string, string> = {
    'REDEEM RIGHT': 'Entered the right code',
    'REDEEM WRONG': 'Entered a wrong code',
    'REDEEM NONE': 'Entered a code, which was not compared',
};
export const whatWasDone = (stage: string, codeResult: string) =>
    stage === 'SCAN' ? 'Scanned the label' : lookUp(DONE, `${stage} ${codeResult}`) ?? `Something else (${stage})`;

// The titles of the page of the buyer (src/verify/texts.ts), which the staff application must not
// load. texts.test.ts keeps the two in step. READY has no title there: the page asks for the code.
const TOLD: Record<Check['result'], string> = {
    READY: 'Label found, code asked for',
    NOT_REGISTERED: 'Not registered',
    RECORD_MISMATCH: 'Record does not match',
    RECALLED: 'Recalled: do not use',
    TRY_LATER: 'Too many wrong codes',
    WRONG_CODE: 'Scratch code does not match',
    NO_SALE: 'No sale recorded',
    ALREADY_CHECKED: 'You already checked this pack',
    ALREADY_USED: 'Code already used: possible copy',
    WAITING: 'Not confirmed yet',
    PASSED: 'Registered pack: checks passed',
};
export const toldTheBuyer = (result: string) => lookUp(TOLD, result) ?? `Another result (${result})`;

// As the page of the buyer shows it: K7QM-2XPA.
export const referenceText = (reference: string) => `${reference.slice(0, 4)}-${reference.slice(4)}`;

export const DECISIONS: Record<Decision, { name: string; meaning: string }> = {
    NO_COPY_FOUND: { name: 'No copy found', meaning: 'An honest explanation was found.' },
    SUSPECTED_COPY: {
        name: 'Suspected copy',
        meaning: 'A copy is likely. You can then ask for a recall of the batch. Nothing is asked for by itself.',
    },
    INCONCLUSIVE: { name: 'Inconclusive', meaning: 'It could not be decided.' },
};
export const decisionName = (decision: string) => lookUp(DECISIONS, decision)?.name ?? `Another decision (${decision})`;
