import { useQuery } from '@tanstack/react-query';
import { api, type Schemas } from '../../api/client';

export type Organisation = Schemas['OrganisationOut'];

// 100 is the most that the API gives at once. The network has four.
export const useOrganisations = () => useQuery({
    queryKey: ['/organisations'],
    queryFn: async ({ signal }) => (await api<Organisation[]>('GET', '/organisations?limit=100', { signal })).data,
});

// The name of an organisation, or its ID on the ledger as long as the names are not there.
export function useOrganisationName() {
    const { data } = useOrganisations();
    return (mspId: string) => data?.find(each => each.mspId === mspId)?.name ?? mspId;
}
