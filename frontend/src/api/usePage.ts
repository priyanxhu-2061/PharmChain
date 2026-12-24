// One page of a list. The filters and the page number are in the URL, so that a list can be
// reloaded, bookmarked and found again with the browser's back button.
import { useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router';
import { api } from './client';

const PAGE_SIZE = 50;

export interface List<T> {
    rows: T[] | undefined;
    loading: boolean;
    error: Error | null;
    reload(): void;
    filters: Record<string, string>;
    setFilter(name: string, value: string): void;
    page: number;
    hasNext: boolean;
    goTo(page: number): void;
}

// "filters" names each filter as the API does, with its value when the URL has none.
export function usePage<T>(path: string, filters: Record<string, string> = {}): List<T> {
    const [params, setParams] = useSearchParams();
    const inUrl = params.get('page') ?? '';
    const page = /^[1-9]\d{0,5}$/.test(inUrl) ? Number(inUrl) : 1;
    const values = Object.fromEntries(Object.entries(filters).map(([name, usual]) => [name, params.get(name) ?? usual]));

    const query = new URLSearchParams();
    for (const [name, value] of Object.entries(values)) {
        // The API refuses some empty values.
        if (value.trim()) {
            query.set(name, value.trim());
        }
    }
    // One more than is shown, only to know whether there is a next page.
    query.set('limit', String(PAGE_SIZE + 1));
    query.set('offset', String((page - 1) * PAGE_SIZE));
    const address = `${path}?${query}`;

    const { data, isPending, error, refetch } = useQuery({
        queryKey: [path, address],
        queryFn: async ({ signal }) => (await api<T[]>('GET', address, { signal })).data,
    });

    return {
        rows: data?.slice(0, PAGE_SIZE),
        loading: isPending,
        error,
        reload: () => void refetch(),
        filters: values,
        setFilter: (name, value) => setParams(now => {
            const next = new URLSearchParams(now);
            next.delete('page');
            if (value === filters[name]) {
                next.delete(name);
            } else {
                next.set(name, value);
            }
            return next;
        }, { replace: true }),
        page,
        hasNext: (data?.length ?? 0) > PAGE_SIZE,
        goTo: wanted => setParams(now => {
            const next = new URLSearchParams(now);
            next.set('page', String(wanted));
            return next;
        }),
    };
}
