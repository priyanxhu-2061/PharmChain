import { CircleAlert, Info, type LucideIcon, TriangleAlert } from 'lucide-react';
import { type BadgeTone, StatusBadge } from '../../components/StatusBadge';
import { SEVERITIES } from './texts';

const LOOKS: Record<string, { icon: LucideIcon; tone: BadgeTone }> = {
    HIGH: { icon: TriangleAlert, tone: 'bad' },
    MEDIUM: { icon: CircleAlert, tone: 'waiting' },
    LOW: { icon: Info, tone: 'plain' },
};

export function Severity({ severity }: { severity: string }) {
    const { icon, tone } = LOOKS[severity] ?? LOOKS.LOW;
    return <StatusBadge tone={tone} icon={icon}>{SEVERITIES[severity as keyof typeof SEVERITIES] ?? severity}</StatusBadge>;
}
