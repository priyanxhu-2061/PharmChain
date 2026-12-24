import { SENTENCES } from '../../api/errors';
import { isExpired } from '../batches/expiry';
import { PACK_STATES, type Pack } from '../packs/PackState';

// Why a pack cannot be sold, or null: the rules of RecordSale in chaincode/src/verification.ts, in
// its words. The contract decides: this only spares the user a refusal.
export function whyNotSold({ status, recalled, pending, expiryDate }: Pack): string | null {
    if (status === 'SOLD' || status === 'REDEEMED') {
        return SENTENCES.ALREADY_SOLD;
    }
    if (recalled) {
        return SENTENCES.RECALLED;
    }
    if (isExpired(expiryDate)) {
        return SENTENCES.EXPIRED;
    }
    if (pending) {
        return SENTENCES.CHANGE_PENDING;
    }
    return status === 'AT_PHARMACY' ? null : `Only packs with the state "${PACK_STATES.AT_PHARMACY.name}" can be sold.`;
}
