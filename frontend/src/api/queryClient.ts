import { QueryClient } from '@tanstack/react-query';

// Nothing is retried in the background: a failed read shows its error with a "Try again" button.
// "always": without it a read waits in silence while the browser believes to be offline.
export const createQueryClient = () => new QueryClient({
    defaultOptions: { queries: { retry: false, networkMode: 'always' } },
});
