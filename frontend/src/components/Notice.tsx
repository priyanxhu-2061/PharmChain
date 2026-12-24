import { CircleCheck, CircleX, Clock, Info, type LucideIcon, TriangleAlert } from 'lucide-react';
import type { ReactNode } from 'react';

export type NoticeTone = 'warning' | 'error' | 'waiting' | 'success' | 'neutral';

const TONES: Record<NoticeTone, { icon: LucideIcon; look: string }> = {
    warning: { icon: TriangleAlert, look: 'border-warn-line bg-warn text-warn-ink' },
    error: { icon: CircleX, look: 'border-bad-line bg-bad-soft text-bad' },
    waiting: { icon: Clock, look: 'border-warn-line bg-warn text-warn-ink' },
    success: { icon: CircleCheck, look: 'border-line bg-white text-good' },
    neutral: { icon: Info, look: 'border-line bg-white text-ink' },
};

// A message in the page, with an icon and words. An error is read out at once by a screen reader,
// the others when it pauses.
export function Notice({ tone, title, action, children }: {
    tone: NoticeTone; title: string; action?: { label: string; run: () => void }; children?: ReactNode;
}) {
    const { icon: Icon, look } = TONES[tone];
    return (
        <div role={tone === 'error' ? 'alert' : 'status'} className={`flex gap-3 rounded-md border px-[18px] py-[14px] ${look}`}>
            <Icon size={24} className="shrink-0" aria-hidden/>
            <div className="min-w-0 wrap-anywhere">
                <p className="font-semibold">{title}</p>
                {children && <div className="text-ink">{children}</div>}
                {action && <button type="button" className="btn btn-secondary mt-3" onClick={action.run}>{action.label}</button>}
            </div>
        </div>
    );
}
