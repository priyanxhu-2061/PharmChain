// One page of a list. The filters and the page number are in the URL, so that a list can be
// reloaded, bookmarked and found again with the browser's back button.
import { useQuery } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';
import { useSearchParams } from 'react-router';
import { api } from './client';

const PAGE_SIZE = 50;
// The API takes no offset above 1,000,000.
const LAST_PAGE = 1_000_000 / PAGE_SIZE + 1;

export interface List<T> {
    rows: T[] | undefined;
    loading: boolean;
    error: Error | null;
    reload(): void;
    filters: Record<string, string>;
    setFilter(name: string, value: string): void;
    setFilters(values: Record<string, string>): void;
    page: number;
    hasNext: boolean;
    goTo(page: number): void;
}

// "filters" names each filter as the API does, with its value when the URL has none. "known" lists
// the values of a filter that has only some: any other in the URL counts as none.
export function usePage<T>(path: string, filters: Record<string, string> = {}, known: Record<string, readonly string[]> = {}): List<T> {
    const [params, setParams] = useSearchParams();
    const inUrl = params.get('page') ?? '';
    const page = /^[1-9]\d{0,5}$/.test(inUrl) && Number(inUrl) <= LAST_PAGE ? Number(inUrl) : 1;
    const values = Object.fromEntries(Object.entries(filters).map(([name, usual]) => {
        const value = params.get(name);
        return [name, value === null || (known[name] && !known[name].includes(value)) ? usual : value];
    }));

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

    // The router gives the new parameters only with the next drawing. Kept here until then, so that
    // a second change in the same moment does not undo the first.
    const newest = useRef(params);
    useEffect(() => {
        newest.current = params;
    }, [params]);
    function change(edit: (next: URLSearchParams) => void, replace: boolean) {
        const next = new URLSearchParams(newest.current);
        edit(next);
        newest.current = next;
        setParams(next, { replace });
    }
    const setFilters = (wanted: Record<string, string>) => change(next => {
        next.delete('page');
        for (const [name, value] of Object.entries(wanted)) {
            if (value === filters[name]) {
                next.delete(name);
            } else {
                next.set(name, value);
            }
        }
    }, true);

    return {
        rows: data?.slice(0, PAGE_SIZE),
        loading: isPending,
        error,
        reload: () => void refetch(),
        filters: values,
        setFilter: (name, value) => setFilters({ [name]: value }),
        setFilters,
        page,
        hasNext: page < LAST_PAGE && (data?.length ?? 0) > PAGE_SIZE,
        goTo: wanted => change(next => next.set('page', String(wanted)), false),
    };
}
