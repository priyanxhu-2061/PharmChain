import { Clock, type LucideIcon } from 'lucide-react';
import type { ReactNode } from 'react';

export type BadgeTone = 'good' | 'bad' | 'waiting' | 'plain';
const COLOURS: Record<BadgeTone, string> = { good: 'text-good', bad: 'text-bad', waiting: 'text-wait', plain: 'text-ink' };

// A status is always an icon and words. The colour only helps.
export function StatusBadge({ tone, icon: Icon, children }: { tone: BadgeTone; icon: LucideIcon; children: ReactNode }) {
    return (
        <span className={`inline-flex items-center gap-1.5 text-[14.5px] font-medium whitespace-nowrap ${COLOURS[tone]}`}>
            <Icon size={17} aria-hidden/>{children}
        </span>
    );
}

// For everything whose "pending" is true: neither success nor failure.
export const WaitingForLedger = () => <StatusBadge tone="waiting" icon={Clock}>Waiting for ledger</StatusBadge>;
