import { useQuery } from '@tanstack/react-query';
import type { Schemas } from '../../api/client';
import { readOnce, useReading } from '../../api/reading';

export type Organisation = Schemas['OrganisationOut'];

export const ORGANISATIONS = 'organisations';
const KEY = ['/organisations'];
// 100 is the most that the API gives at once. The network has four.
const PATH = '/organisations?limit=100';

export const useOrganisations = () => useQuery({ queryKey: KEY, queryFn: readOnce<Organisation[]>(PATH), select: ({ value }) => value });
// The same, for the page that changes them.
export const useOrganisationsReading = () => useReading<Organisation[]>(ORGANISATIONS, KEY, PATH);

// The name of an organisation, or its ID on the ledger as long as the names are not there.
export function useOrganisationName() {
    const { data } = useOrganisations();
    return (mspId: string) => data?.find(each => each.mspId === mspId)?.name ?? mspId;
}
