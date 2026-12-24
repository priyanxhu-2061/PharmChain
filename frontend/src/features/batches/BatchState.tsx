import { CircleCheck, TriangleAlert } from 'lucide-react';
import type { Schemas } from '../../api/client';
import { StatusBadge, WaitingForLedger } from '../../components/StatusBadge';
import { isExpired } from './expiry';

export type Batch = Schemas['BatchOut'];

// A recall in force comes first, even while another change is waiting.
export function BatchState({ batch: { recallStatus, pending } }: { batch: Batch }) {
    if (recallStatus === 'RECALLED') {
        return <StatusBadge tone="bad" icon={TriangleAlert}>Recalled</StatusBadge>;
    }
    if (pending) {
        return <WaitingForLedger/>;
    }
    if (recallStatus === 'REQUESTED') {
        return <StatusBadge tone="waiting" icon={TriangleAlert}>Recall requested</StatusBadge>;
    }
    return <StatusBadge tone="good" icon={CircleCheck}>Registered</StatusBadge>;
}

// Why no packs can be made of this batch, or null. RegisterMedicineUnits in chaincode/src/medicine.ts
// refuses a recalled and an expired batch; a recall that is only requested stops nothing. The
// contract decides: this only spares the user a refusal.
export function whyNoPacks({ status, pending, recallStatus, expiryDate }: Batch): string | null {
    if (recallStatus === 'RECALLED') {
        return 'This batch is recalled, so no more packs can be made.';
    }
    if (status !== 'COMMITTED') {
        return 'The ledger has not confirmed this batch yet. Packs can be made once it has.';
    }
    if (pending) {
        return 'A change of this batch is waiting for the ledger. Packs can be made once it is settled.';
    }
    if (isExpired(expiryDate)) {
        return 'This batch has expired, so no more packs can be made.';
    }
    return null;
}
