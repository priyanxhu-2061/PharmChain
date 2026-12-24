// Data that an action depends on, and whether it is newer than the last answer about it.
import { type QueryKey, useQuery } from '@tanstack/react-query';
import { api } from './client';

// A clock that only counts, to tell which of two things came first. For each subject, such as a
// shipment: when a write about it was last answered. What was read before that may be out of date, so
// nothing is offered on it, also after the page was left and opened again.
let clock = 0;
const tick = () => ++clock;
const lastAnswer = new Map<string, number>();
export const noteAnswer = (subject: string) => void lastAnswer.set(subject, tick());

interface Read<T> {
    begun: number;
    value: T;
}
export const readOnce = <T>(path: string) => async ({ signal }: { signal: AbortSignal }): Promise<Read<T>> => {
    const begun = tick();
    return { begun, value: (await api<T>('GET', path, { signal })).data };
};

// How it was read. "fresh": after the last answer.
export interface Reading {
    fresh: boolean;
    failed: boolean;
    again: () => void;
}

export function useReading<T>(subject: string, queryKey: QueryKey, path: string, options: { gcTime?: number } = {}) {
    const { data, error, isFetching, refetch } = useQuery({ queryKey, queryFn: readOnce<T>(path), ...options });
    const reading: Reading = {
        fresh: !!data && data.begun > (lastAnswer.get(subject) ?? 0),
        failed: !!error && !isFetching,
        again: () => void refetch(),
    };
    return { value: data?.value, error, isFetching, reading };
}
