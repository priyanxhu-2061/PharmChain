import { useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import type { Write } from './useWrite';

// Reads everything on screen again after each answer to a write. After a refusal too: often someone
// else had changed the data.
export function useRefreshAfter({ state, data, error }: Write<unknown>) {
    const queryClient = useQueryClient();
    useEffect(() => {
        if (state !== 'idle' && state !== 'sending') {
            void queryClient.invalidateQueries();
        }
    }, [queryClient, state, data, error]);
}
