import { Ban, CircleCheck, CircleX, type LucideIcon, Truck } from 'lucide-react';
import type { Schemas } from '../../api/client';
import { type BadgeTone, StatusBadge, WaitingForLedger } from '../../components/StatusBadge';

const STATES: Record<string, { name: string; icon: LucideIcon; tone: BadgeTone }> = {
    OPEN: { name: 'Open', icon: Truck, tone: 'plain' },
    ACCEPTED: { name: 'Accepted', icon: CircleCheck, tone: 'good' },
    REJECTED: { name: 'Rejected', icon: CircleX, tone: 'bad' },
    CANCELLED: { name: 'Cancelled', icon: Ban, tone: 'plain' },
};

export function ShipmentState({ shipment: { status, pending } }: { shipment: Pick<Schemas['ShipmentOut'], 'status' | 'pending'> }) {
    if (pending) {
        return <WaitingForLedger/>;
    }
    const { name, icon, tone } = STATES[status] ?? { name: status, icon: Truck, tone: 'plain' };
    return <StatusBadge tone={tone} icon={icon}>{name}</StatusBadge>;
}
