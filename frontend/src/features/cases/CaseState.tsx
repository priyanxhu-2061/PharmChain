import { CircleCheck, CircleHelp, FolderOpen, type LucideIcon, TriangleAlert } from 'lucide-react';
import type { Schemas } from '../../api/client';
import { type BadgeTone, StatusBadge } from '../../components/StatusBadge';
import { decisionName } from '../alerts/texts';

export type Case = Schemas['CaseOut'];

const LOOKS: Record<string, { icon: LucideIcon; tone: BadgeTone }> = {
    NO_COPY_FOUND: { icon: CircleCheck, tone: 'plain' },
    SUSPECTED_COPY: { icon: TriangleAlert, tone: 'bad' },
    INCONCLUSIVE: { icon: CircleHelp, tone: 'plain' },
};

export const CaseOpen = () => <StatusBadge tone="waiting" icon={FolderOpen}>Case open</StatusBadge>;

// Open, or the decision it was closed with.
export function CaseState({ status, decision }: Pick<Case, 'status' | 'decision'>) {
    if (status === 'OPEN' || !decision) {
        return <CaseOpen/>;
    }
    const { icon, tone } = LOOKS[decision] ?? LOOKS.INCONCLUSIVE;
    return <StatusBadge tone={tone} icon={icon}>{decisionName(decision)}</StatusBadge>;
}
