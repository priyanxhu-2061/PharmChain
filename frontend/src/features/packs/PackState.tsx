import { Box, Building2, CalendarX, CheckCheck, Check, CircleCheck, type LucideIcon, TriangleAlert, Truck } from 'lucide-react';
import type { Schemas } from '../../api/client';
import { type BadgeTone, StatusBadge, WaitingForLedger } from '../../components/StatusBadge';
import { isExpired } from '../batches/expiry';

export type Pack = Schemas['UnitOut'];

// The one place that names the states of a pack (UnitStatus in chaincode/src/model.ts).
export const PACK_STATES: Record<string, { name: string; icon: LucideIcon; tone: BadgeTone }> = {
    REGISTERED: { name: 'Registered', icon: CircleCheck, tone: 'good' },
    IN_TRANSIT: { name: 'In transit', icon: Truck, tone: 'plain' },
    AT_DISTRIBUTOR: { name: 'At distributor', icon: Building2, tone: 'good' },
    AT_PHARMACY: { name: 'At pharmacy', icon: Box, tone: 'good' },
    SOLD: { name: 'Sold', icon: Check, tone: 'plain' },
    REDEEMED: { name: 'Redeemed', icon: CheckCheck, tone: 'plain' },
};

export function PackStatus({ status }: { status: string }) {
    const { name, icon, tone } = PACK_STATES[status] ?? { name: status, icon: Box, tone: 'plain' };
    return <StatusBadge tone={tone} icon={icon}>{name}</StatusBadge>;
}

// A pack in stock. A recall comes first. It and a passed expiry date do not hide where the pack is.
// While a change is waiting, our copy of the state may be out of date or not on the ledger at all.
export function PackState({ pack: { status, pending, recalled, expiryDate } }: { pack: Pack }) {
    return (
        <span className="flex flex-wrap gap-x-3 gap-y-1">
            {recalled && <StatusBadge tone="bad" icon={TriangleAlert}>Recalled</StatusBadge>}
            {isExpired(expiryDate) && <StatusBadge tone="bad" icon={CalendarX}>Expired</StatusBadge>}
            {pending ? <WaitingForLedger/> : <PackStatus status={status}/>}
        </span>
    );
}
