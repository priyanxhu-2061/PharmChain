import { Ban, CircleCheck, CircleX, Clock, Info, type LucideIcon, TriangleAlert } from 'lucide-react';
import type { ReactNode } from 'react';
import type { Check, ResultCode } from './ask';
import { momentOf } from './dates';
import { Pack, Rows } from './Pack';
import { type Remark, Remarks, remarksOn } from './Remarks';
import { Heading } from './Screen';
import { TEXTS } from './texts';

type Tone = 'good' | 'bad' | 'warning';
const COLOURS: Record<Tone, { box: string; title: string }> = {
    good: { box: 'border-good bg-white', title: 'text-good' },
    bad: { box: 'border-bad bg-bad-soft', title: 'text-bad' },
    warning: { box: 'border-wait bg-warn', title: 'text-warn-ink' },
};
const LOOKS: Record<ResultCode, [Tone, LucideIcon]> = {
    NOT_REGISTERED: ['bad', CircleX],
    RECORD_MISMATCH: ['bad', CircleX],
    RECALLED: ['bad', Ban],
    TRY_LATER: ['warning', Clock],
    WRONG_CODE: ['warning', TriangleAlert],
    NO_SALE: ['warning', TriangleAlert],
    ALREADY_CHECKED: ['good', CircleCheck],
    ALREADY_USED: ['bad', TriangleAlert],
    WAITING: ['warning', Clock],
    PASSED: ['good', CircleCheck],
};

export const Head = ({ tone, icon: Icon, title, lines }: { tone: Tone; icon: LucideIcon; title: string; lines: string[] }) => (
    <div className={`rounded-md border-2 px-4 py-4 ${COLOURS[tone].box}`}>
        <Icon size={44} className={COLOURS[tone].title} aria-hidden/>
        <Heading className={`mt-2 ${COLOURS[tone].title}`}>{title}</Heading>
        {lines.map(line => <p key={line} className="mt-2">{line}</p>)}
    </div>
);
const headOf = ({ title, advice, tone, icon }: Remark) =>
    <Head tone={tone === 'error' ? 'bad' : 'warning'} icon={icon} title={title} lines={[advice]}/>;

interface Props {
    check: Check;
    // No answer came: WAITING is then the page's own word, without a reference or a time.
    unanswered?: boolean;
    sending: boolean;
    // What can be done about this result, if anything can.
    onAgain?: () => void;
    onLeave: () => void;
}

export function Result({ check, unanswered = false, sending, onAgain, onLeave }: Props) {
    const words = TEXTS.result;
    const code = check.result as ResultCode;
    const { title, advice, firstUse } = TEXTS.results[code];
    const [tone, icon] = LOOKS[code];
    const lines = [...(unanswered ? [words.lost] : []), advice, ...(firstUse && check.firstUsedAt ? [firstUse(momentOf(check.firstUsedAt))] : [])];
    const remarks = remarksOn(check);
    // A pack that is expired, may be recalled or had unusual activity must not look like a pass at first
    // sight. So the remark is then the heading, and the result stands below it without its colour.
    const [first, ...others] = remarks;
    const remarkLeads = tone === 'good' && first;
    const again = code === 'WRONG_CODE' ? words.enterAgain : code === 'NO_SALE' ? words.checkAgain : words.askAgain;
    return (
        <>
            {remarkLeads ? headOf(first) : <Head tone={tone} icon={icon} title={title} lines={lines}/>}
            <Remarks remarks={remarkLeads ? others : remarks}/>
            {onAgain && (
                <button type="button" className="btn btn-wide mt-4" aria-disabled={sending} onClick={onAgain}>{sending ? words.asking : again}</button>
            )}
            {remarkLeads && (
                <div className="mt-4 flex gap-3 rounded-md border border-line bg-white px-[18px] py-[14px]">
                    <Info size={24} className="shrink-0" aria-hidden/>
                    <div><h2 className="font-semibold">{title}</h2>{lines.map(line => <p key={line}>{line}</p>)}</div>
                </div>
            )}
            {check.pack && <Pack pack={check.pack}/>}
            {!unanswered && (
                <div className="mt-4 px-4">
                    <Rows rows={[
                        ...(check.reference ? [[words.reference, <span className="font-mono">{check.reference.slice(0, 4)}-{check.reference.slice(4)}</span>] as [string, ReactNode]] : []),
                        [words.time, momentOf(check.checkedAt)],
                    ]}/>
                    {check.reference && <p className="mt-1 text-quiet">{words.referenceHint}</p>}
                </div>
            )}
            <p className="mt-4 border-t border-line pt-4">{words.limit}</p>
            <button type="button" className="btn btn-secondary btn-wide mt-6" onClick={onLeave}>{words.another}</button>
        </>
    );
}
