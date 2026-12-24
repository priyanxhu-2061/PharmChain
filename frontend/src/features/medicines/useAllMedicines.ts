import { useQuery } from '@tanstack/react-query';
import { api, type Schemas } from '../../api/client';

export type Medicine = Schemas['MedicineOut'];
// The most that the API gives at once.
const AT_ONCE = 100;

async function readAll(signal: AbortSignal): Promise<Medicine[]> {
    // By ID, because one added in the meantime moves the others along, and one could come twice.
    const all = new Map<string, Medicine>();
    for (let offset = 0; ; offset += AT_ONCE) {
        const { data } = await api<Medicine[]>('GET', `/medicines?limit=${AT_ONCE}&offset=${offset}`, { signal });
        data.forEach(medicine => all.set(medicine.id, medicine));
        if (data.length < AT_ONCE) {
            return [...all.values()];
        }
    }
}

// Every medicine, for a choice or to find one by its ID: the API has no address for a single one.
export const useAllMedicines = () => useQuery({ queryKey: ['/medicines', 'all'], queryFn: ({ signal }) => readAll(signal) });
