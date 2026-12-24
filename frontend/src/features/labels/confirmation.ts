import type { Schemas } from '../../api/client';
import { sentence } from '../../api/errors';
import { canSendAgain, operatorDecides, type Write } from '../../api/useWrite';
import { SIGNED_IN_ANEW } from '../../components/WriteResult';

export type Group = Schemas['UnitGroupOut'];

// What is known of the packs on a label sheet. "said": what became of asking again.
export type Confirmation =
    | { state: 'confirmed' | 'confirmed-later' | 'mismatch' | 'gone' }
    | { state: 'waiting'; asking: boolean; said?: string };

const sameUnits = (one: string[], other: string[]) =>
    one.length === other.length && [...one].sort().join() === [...other].sort().join();

// "first" is the answer that held the labels; "write" may by now have repeated the request, whose
// answers never hold labels.
export function confirmationOf(first: Group, { state, data, error }: Write<Group>): Confirmation {
    if (first.status === 'COMMITTED') {
        return { state: 'confirmed' };
    }
    switch (state) {
        case 'committed':
            return { state: data && sameUnits(first.unitCodes, data.unitCodes) ? 'confirmed-later' : 'mismatch' };
        case 'refused':
            return { state: 'gone' };
        case 'unknown':
            return operatorDecides(error) ? { state: 'gone' }
                : { state: 'waiting', asking: false, said: canSendAgain(error) ? `${SIGNED_IN_ANEW} Ask again.` : sentence(error) };
        case 'sending':
            return { state: 'waiting', asking: true, said: 'Asking.' };
        default:
            return { state: 'waiting', asking: false, said: data === first ? undefined : 'Asked again: still not confirmed.' };
    }
}
