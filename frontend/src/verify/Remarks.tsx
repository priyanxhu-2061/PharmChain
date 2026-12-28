import { type LucideIcon, ScanSearch, TriangleAlert } from 'lucide-react';
import { Notice } from '../components/Notice';
import type { Check } from './ask';
import { dayOf } from './dates';
import { TEXTS } from './texts';

export interface Remark {
    title: string;
    advice: string;
    tone: 'error' | 'warning';
    // For the remark that is the heading of a result.
    icon: LucideIcon;
}

// What is to be said of the pack beside the result, the worst first. Unusual activity comes with PASSED
// only: the server says so.
export function remarksOn({ expired, recallRequested, unusualActivity, pack }: Check): Remark[] {
    const words = TEXTS.result;
    return [
        ...(expired ? [{ title: words.expiredTitle, advice: pack ? words.expired(dayOf(pack.expiryDate)) : words.expiredNoDate, tone: 'error' as const, icon: TriangleAlert }] : []),
        ...(recallRequested ? [{ title: words.recallTitle, advice: words.recall, tone: 'warning' as const, icon: TriangleAlert }] : []),
        ...(unusualActivity ? [{ title: words.unusualTitle, advice: words.unusual, tone: 'warning' as const, icon: ScanSearch }] : []),
    ];
}

export const Remarks = ({ remarks }: { remarks: Remark[] }) => remarks.map(({ title, advice, tone }) => (
    <div key={title} className="mt-4"><Notice tone={tone} title={title}>{advice}</Notice></div>
));
