import type { Role } from '../../session/useSession';
import { PACK_STATES, type Pack } from '../packs/PackState';

// The most packs that one shipment takes (MAX_GROUP in chaincode/src/model.ts).
export const MOST_PACKS = 100;

// ROUTES in chaincode/src/shipment.ts: the state a pack leaves from, and who may receive it. The
// contract decides: this only spares the user a refusal.
export const ROUTES: Partial<Record<Role, { holds: string; receiver: Role; receiverName: string }>> = {
    MANUFACTURER: { holds: 'REGISTERED', receiver: 'DISTRIBUTOR', receiverName: 'distributor' },
    DISTRIBUTOR: { holds: 'AT_DISTRIBUTOR', receiver: 'PHARMACY', receiverName: 'pharmacy' },
};

// Why this organisation cannot ship a pack, or null. The expiry date is no reason: the contract
// does not ask for it here.
export function whyNotShipped({ ownerMsp, recalled, pending, status }: Pack, mspId: string, holds: string): string | null {
    if (ownerMsp !== mspId) {
        return 'Held by another organisation.';
    }
    if (recalled) {
        return 'Recalled packs cannot be shipped.';
    }
    if (pending) {
        return 'An earlier change must be settled first.';
    }
    if (status === 'IN_TRANSIT') {
        return 'It is already in a shipment.';
    }
    return status === holds ? null : `Only packs with the state "${PACK_STATES[holds].name}" can be shipped.`;
}
