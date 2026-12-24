import { focusManager, QueryClient } from '@tanstack/react-query';

// By itself the library reads the page again as soon as the tab is shown. SessionProvider starts that
// instead, once it knows that the same person is still signed in.
focusManager.setEventListener(() => undefined);

// Nothing is retried in the background: a failed read shows its error with a "Try again" button.
// "always": without it a read waits in silence while the browser believes to be offline.
export const createQueryClient = () => new QueryClient({
    defaultOptions: { queries: { retry: false, networkMode: 'always' } },
});
