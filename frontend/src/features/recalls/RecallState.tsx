import { CircleX, Clock, type LucideIcon, TriangleAlert } from 'lucide-react';
import type { Schemas } from '../../api/client';
import { type BadgeTone, StatusBadge, WaitingForLedger } from '../../components/StatusBadge';

export type Recall = Schemas['RecallOut'];

const STATES: Record<string, { name: string; icon: LucideIcon; tone: BadgeTone }> = {
    OPEN: { name: 'Requested', icon: Clock, tone: 'waiting' },
    APPROVED: { name: 'Recalled', icon: TriangleAlert, tone: 'bad' },
    REJECTED: { name: 'Rejected', icon: CircleX, tone: 'plain' },
};

export function RecallState({ recall: { status, pending } }: { recall: Recall }) {
    if (pending) {
        return <WaitingForLedger/>;
    }
    const { name, icon, tone } = STATES[status] ?? { name: status, icon: Clock, tone: 'plain' };
    return <StatusBadge tone={tone} icon={icon}>{name}</StatusBadge>;
}
