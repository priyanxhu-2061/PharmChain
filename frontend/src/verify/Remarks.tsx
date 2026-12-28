import { Notice } from '../components/Notice';
import type { Check } from './ask';
import { dayOf } from './dates';
import { TEXTS } from './texts';

export interface Remark {
    title: string;
    advice: string;
    tone: 'error' | 'warning';
}

// What is true of the pack whatever the result is, the worse one first.
export function remarksOn({ expired, recallRequested, pack }: Check): Remark[] {
    const words = TEXTS.result;
    return [
        ...(expired ? [{ title: words.expiredTitle, advice: pack ? words.expired(dayOf(pack.expiryDate)) : words.expiredNoDate, tone: 'error' as const }] : []),
        ...(recallRequested ? [{ title: words.recallTitle, advice: words.recall, tone: 'warning' as const }] : []),
    ];
}

export const Remarks = ({ remarks }: { remarks: Remark[] }) => remarks.map(({ title, advice, tone }) => (
    <div key={title} className="mt-4"><Notice tone={tone} title={title}>{advice}</Notice></div>
));
