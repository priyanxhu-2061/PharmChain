import { useEffect, useLayoutEffect, useRef } from 'react';
import { useBlocker } from 'react-router';
import { operatorDecides, type Write } from '../api/useWrite';
import { Dialog } from './Dialog';

// What leaving the page would lose, for the user.
export type LeaveReason = string;

// The key of a write lives in the page. Once the page is gone, nobody can ask what became of it.
export function unsettled(...writes: Write<unknown>[]): LeaveReason | null {
    const unknown = writes.filter(({ state }) => state === 'unknown');
    if (unknown.some(({ error }) => operatorDecides(error))) {
        return 'An operator of MediShield must check your last request, and only this page says so. Tell the operator before you leave, and do not enter it a second time.';
    }
    if (unknown.length) {
        return 'Nobody knows yet whether your last request was done. If you leave, this page can no longer ask. Look in the lists before you enter it again.';
    }
    if (writes.some(({ state }) => state === 'sending')) {
        return 'Your last request is still being sent. If you leave now, you will not see what became of it. Look in the lists before you enter it again.';
    }
    return null;
}

// Asks before the page is left, reloaded or closed, as long as there is a reason. Render it once
// for each page, also without a reason: the router takes one blocker at a time.
export function LeaveWarning({ reason }: { reason: LeaveReason | null }) {
    // A change of the filters or the page number leaves the page where it is.
    const blocker = useBlocker(({ currentLocation, nextLocation }) =>
        reason !== null && currentLocation.pathname !== nextLocation.pathname);
    const { state, reset } = blocker;

    useEffect(() => {
        if (reason === null) {
            return;
        }
        // The browser shows its own words here.
        const ask = (event: BeforeUnloadEvent) => event.preventDefault();
        window.addEventListener('beforeunload', ask);
        return () => window.removeEventListener('beforeunload', ask);
    }, [reason]);

    // Something was settled while the question was open. Stay, so that the user sees the outcome, and
    // "Leave" never answers another question than the one that was read. Before the browser paints.
    const last = useRef(reason);
    useLayoutEffect(() => {
        if (last.current !== reason) {
            last.current = reason;
            if (state === 'blocked') {
                reset();
            }
        }
    }, [reason, state, reset]);

    if (reason === null || blocker.state !== 'blocked') {
        return null;
    }
    return (
        <Dialog title="Leave this page?" onClose={blocker.reset}>
            <p className="mb-5">{reason}</p>
            <div className="flex flex-wrap gap-3">
                <button type="button" className="btn" onClick={blocker.reset}>Stay on this page</button>
                <button type="button" className="btn btn-secondary" onClick={blocker.proceed}>Leave</button>
            </div>
        </Dialog>
    );
}
