// Who is signed in. The session lasts 15 minutes and cannot be extended. When it ends, a window
// for signing in opens over the page, and the page stays as it is: typed text and unprinted
// labels exist nowhere else.
import { focusManager, useQueryClient } from '@tanstack/react-query';
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router';
import { api, ApiError, onSessionProblem, type Schemas, setCsrfToken } from '../api/client';
import { sentence } from '../api/errors';
import { Loading } from '../components/Loading';
import { Notice } from '../components/Notice';
import { SignInPage, SignInWindow } from './SignIn';
import { type Session, SessionContext, type SessionUser } from './useSession';

type State =
    | { status: 'loading' }
    | { status: 'failed'; error: unknown }
    | { status: 'out' }
    | { status: 'in'; user: SessionUser; ended: boolean }
    // Between two people: nothing of the first is on screen any more, and all pages start anew.
    | { status: 'leaving'; next: State };

const readSession = async () => (await api<Schemas['SessionOut']>('GET', '/auth/me')).data;

export function SessionProvider({ children }: { children: ReactNode }) {
    const queryClient = useQueryClient();
    const navigate = useNavigate();
    const { pathname } = useLocation();
    const [state, setState] = useState<State>({ status: 'loading' });
    const [signOutUnconfirmed, setSignOutUnconfirmed] = useState(false);
    // The present user, for answers that arrive later.
    const current = useRef<SessionUser | null>(null);
    const windowOpen = useRef(false);
    const checking = useRef(false);
    const signingIn = useRef(false);
    const shownAgain = useRef(false);

    const adopt = useCallback((session: Schemas['SessionOut']) => {
        const user = session.user as SessionUser;
        const before = current.current;
        setCsrfToken(session.csrfToken);
        current.current = user;
        windowOpen.current = false;
        setSignOutUnconfirmed(false);
        const next: State = { status: 'in', user, ended: false };
        if (before && before.id !== user.id) {
            setState({ status: 'leaving', next });
            return;
        }
        setState(next);
        // What the page could not read without a session.
        void queryClient.invalidateQueries();
    }, [queryClient]);

    const start = useCallback(async () => {
        setState({ status: 'loading' });
        try {
            adopt(await readSession());
        } catch (error) {
            const nobody = error instanceof ApiError && error.status === 401;
            if (!nobody) {
                setState({ status: 'failed', error });
            } else if (window.location.pathname === '/sign-out') {
                // Whoever signs in here must not be signed out at once.
                setState({ status: 'leaving', next: { status: 'out' } });
            } else {
                setState({ status: 'out' });
            }
        }
    }, [adopt]);

    useEffect(() => void start(), [start]);

    // Runs after the old page is gone, so that it can neither show its data to the next person nor
    // hold up the way to the front door with a warning. The next state waits until the router is
    // there. Otherwise the next person's pages would start at the address of the old one.
    useEffect(() => {
        if (state.status !== 'leaving') {
            return;
        }
        queryClient.clear();
        if (pathname === '/') {
            setState(state.next);
        } else {
            void navigate('/', { replace: true });
        }
    }, [state, pathname, queryClient, navigate]);

    useEffect(() => onSessionProblem(async problem => {
        const user = current.current;
        if (!user) {
            return;
        }
        if (problem === 'changed') {
            try {
                const session = await readSession();
                if (current.current === user) {
                    adopt(session);
                }
            } catch {
                // An ended session was reported on its own. Anything else shows again at the next try.
            }
            return;
        }
        windowOpen.current = true;
        setState(now => now.status === 'in' ? { ...now, ended: true } : now);
    }), [adopt]);

    // Another tab may have signed in someone else. Until this one knows, it would show their data
    // under the first person's name. So it asks when the user comes back to it, also while the
    // window for signing in is open.
    const check = useCallback(async () => {
        const user = current.current;
        if (!user || signingIn.current || checking.current) {
            return;
        }
        checking.current = true;
        try {
            const session = await readSession();
            // Unless someone signed in or out here in the meantime, or is signing in: that decides.
            if (current.current !== user || signingIn.current) {
                return;
            }
            if (session.user.id !== user.id || windowOpen.current) {
                adopt(session);
                return;
            }
            // Only this, so that a write in flight and the page stay as they are.
            setCsrfToken(session.csrfToken);
            if (shownAgain.current) {
                shownAgain.current = false;
                focusManager.onFocus();
            }
        } catch {
            // An ended session was reported on its own. Anything else says nothing about it.
        } finally {
            checking.current = false;
        }
    }, [adopt]);

    useEffect(() => {
        function comeBack(event: Event) {
            if (document.visibilityState !== 'visible') {
                return;
            }
            // Kept, because the "focus" event may have started the check already.
            shownAgain.current ||= event.type === 'visibilitychange';
            void check();
        }
        window.addEventListener('focus', comeBack);
        window.addEventListener('visibilitychange', comeBack);
        return () => {
            window.removeEventListener('focus', comeBack);
            window.removeEventListener('visibilitychange', comeBack);
        };
    }, [check]);

    const signIn = useCallback(async (email: string, password: string) => {
        signingIn.current = true;
        let session: Schemas['SessionOut'];
        try {
            session = (await api<Schemas['SessionOut']>('POST', '/auth/login', { body: { email, password } })).data;
        } catch (error) {
            signingIn.current = false;
            // It may have been done although no answer came, and no check counted in the meantime.
            void check();
            throw error;
        }
        signingIn.current = false;
        adopt(session);
    }, [adopt, check]);

    const signOut = useCallback(() => {
        const answer = api('POST', '/auth/logout');
        // At once, not after the answer: a slow server must not keep the data on screen.
        setCsrfToken('');
        current.current = null;
        windowOpen.current = false;
        setState({ status: 'leaving', next: { status: 'out' } });
        answer.catch((error: unknown) => {
            if (!(error instanceof ApiError && error.status === 401) && !current.current) {
                setSignOutUnconfirmed(true);
            }
        });
    }, []);

    const user = state.status === 'in' ? state.user : null;
    const session = useMemo<Session | null>(() => user && { user, signIn, signOut }, [user, signIn, signOut]);

    if (session && state.status === 'in') {
        return (
            <SessionContext value={session}>
                {children}
                {state.ended && <SignInWindow email={session.user.email} signIn={signIn}/>}
            </SessionContext>
        );
    }
    if (state.status === 'out') {
        return <SignInPage signIn={signIn} signOutUnconfirmed={signOutUnconfirmed}/>;
    }
    if (state.status === 'failed') {
        return (
            <main className="mx-auto max-w-xl px-4 py-10">
                <Notice tone="error" title="MediShield could not be opened" action={{ label: 'Try again', run: () => void start() }}>
                    {sentence(state.error)}
                </Notice>
            </main>
        );
    }
    return <main className="p-10"><Loading/></main>;
}
