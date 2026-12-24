import { Ban, CircleCheck, CircleQuestionMark, Clock, type LucideIcon } from 'lucide-react';
import { type BadgeTone, StatusBadge } from '../../components/StatusBadge';

const STATES: Record<string, { name: string; icon: LucideIcon; tone: BadgeTone }> = {
    APPROVED: { name: 'Approved', icon: CircleCheck, tone: 'good' },
    PENDING: { name: 'Not approved yet', icon: Clock, tone: 'waiting' },
    SUSPENDED: { name: 'Suspended', icon: Ban, tone: 'bad' },
};

// null: the ledger did not answer, or has no record of it. The API does not say which.
export function OrganisationState({ status }: { status: string | null }) {
    const { name, icon, tone } = status === null
        ? { name: 'Not known', icon: CircleQuestionMark, tone: 'plain' as const }
        : STATES[status] ?? { name: status, icon: CircleQuestionMark, tone: 'plain' as const };
    return <StatusBadge tone={tone} icon={icon}>{name}</StatusBadge>;
}
