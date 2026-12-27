import { Ban, CalendarDays, CalendarX, CloudOff, EyeOff, List, type LucideIcon, PenLine, TriangleAlert } from 'lucide-react';
import { dayOf, momentOf } from '../dates';
import { Rows } from '../Pack';
import { Head } from '../Result';
import { TEXTS } from '../texts';
import type { Limited } from './limited';

interface Fact {
    icon: LucideIcon;
    title: string;
    text: string;
    // Reason enough not to use the medicine.
    bad?: boolean;
}

function factsOf({ listedAt, label }: Limited): Fact[] {
    const words = TEXTS.limited;
    const noCode = { icon: EyeOff, title: words.noCodeTitle, text: words.noCode };
    if (!label) {
        return [{ icon: TriangleAlert, title: words.unconfirmedTitle, text: words.unconfirmed }, noCode];
    }
    const date = dayOf(label.expiryDate);
    const time = momentOf(listedAt);
    return [
        // The worst first.
        label.recalled
            ? { icon: Ban, title: words.recalledTitle, text: words.recalled(time), bad: true }
            : { icon: List, title: words.notListedTitle, text: words.notListed(time) },
        label.expired
            ? { icon: CalendarX, title: words.expiredTitle, text: words.expired(date), bad: true }
            : { icon: CalendarDays, title: words.inDateTitle, text: words.inDate(date) },
        { icon: PenLine, title: words.signedTitle, text: words.signed(label.maker) },
        noCode,
    ];
}

const FactLine = ({ fact: { icon: Icon, title, text, bad } }: { fact: Fact }) => (
    <li className="flex gap-3 px-4 py-3">
        <Icon size={24} className={`mt-[2px] shrink-0 ${bad ? 'text-bad' : 'text-quiet'}`} aria-hidden/>
        <div className="min-w-0 wrap-anywhere">
            <p className={`font-semibold ${bad ? 'text-bad' : ''}`}>{title}</p>
            <p>{text}</p>
        </div>
    </li>
);

// Never green, and without a sign of success: this is no pass.
export function LimitedResult({ limited, onAgain, onLeave }: { limited: Limited; onAgain: () => void; onLeave: () => void }) {
    const words = TEXTS.limited;
    const { label, listedAt } = limited;
    const why = words.why(momentOf(listedAt));
    const facts = factsOf(limited);
    // Read first. What it says is then not repeated below.
    const lead = facts.find(({ bad }) => bad);
    return (
        <>
            {lead
                ? <Head tone="bad" icon={lead.icon} title={lead.title} lines={[lead.text]}/>
                : <Head tone="warning" icon={CloudOff} title={words.title} lines={[why]}/>}
            {lead && (
                <div className="mt-4 flex gap-3 rounded-md border border-warn-line bg-warn px-4 py-3">
                    <CloudOff size={24} className="mt-[2px] shrink-0 text-warn-ink" aria-hidden/>
                    <div className="min-w-0"><h2 className="font-semibold text-warn-ink">{words.title}</h2><p>{why}</p></div>
                </div>
            )}
            <ul className="mt-4 divide-y divide-line rounded-md border border-line bg-white">
                {facts.filter(fact => fact !== lead).map(fact => <FactLine key={fact.title} fact={fact}/>)}
            </ul>
            <button type="button" className="btn btn-wide mt-4" onClick={onAgain}>{words.again}</button>
            <p className="mt-2 text-quiet">{words.next}</p>
            {label && (
                <div className="mt-4 rounded-md border border-line bg-white px-4 py-3">
                    <Rows rows={[[TEXTS.pack.batch, label.batchNo], [TEXTS.pack.expiry, dayOf(label.expiryDate)], [TEXTS.pack.maker, label.maker]]}/>
                    <p className="mt-3">{words.noName}</p>
                </div>
            )}
            <p className="mt-4 border-t border-line pt-4">{TEXTS.result.limit}</p>
            <button type="button" className="btn btn-secondary btn-wide mt-6" onClick={onLeave}>{TEXTS.result.another}</button>
        </>
    );
}
