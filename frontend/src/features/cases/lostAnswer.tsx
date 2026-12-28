// When nobody knows what became of a request about a case, or when it came second. The answer does not
// say who was first: it may have been an earlier request of the same person. So the pack is read again,
// and the page shows what is stored now. It never says that nothing was changed.
import { useEffect, useRef, useState } from 'react';
import { ApiError, type Schemas } from '../../api/client';
import { sentence } from '../../api/errors';
import type { Reading } from '../../api/reading';
import type { Write, WriteState } from '../../api/useWrite';
import type { Step } from '../../components/decisions';
import { Notice } from '../../components/Notice';
import { When } from '../../components/When';
import { type Case, CaseState } from './CaseState';
import type { useClosing, useOpening } from './decisions';
import { Person } from './Person';

const doneBefore = (error: unknown) => error instanceof ApiError && ['CASE_OPEN', 'CASE_CLOSED'].includes(error.code);

const isStopped = ({ state, error }: Write<unknown>) => state === 'refused' && error instanceof ApiError && error.code === 'CONFLICT';

// Kept as "unknown" until the pack was read, so that no form and no refusal is shown meanwhile.
const asUnclear = <S extends Step>(step: S, stopped = false): S =>
    stopped || (step.write.state === 'refused' && doneBefore(step.write.error)) ? { ...step, write: { ...step.write, state: 'unknown' } } : step;

// How it came that the pack had to be read. All of them are true whoever was first.
const WHY = {
    lost: 'The answer to your request was lost, so the pack was read again.',
    before: 'This was done before your last request came, perhaps by an earlier one of yours.',
    // CONFLICT: the request waited for the pack, which another closing can hold.
    stopped: 'Your last request took too long and was stopped. Another one closed the case, perhaps an earlier one of yours.',
};
const whyFor = (state: WriteState) => state === 'unknown' ? 'lost' : 'before';

export interface Found {
    action: 'open' | 'close';
    why: keyof typeof WHY;
    // As it was read afterwards. Without it, the request is not seen to be done.
    stored: Case | undefined;
}

export function useFindingOut(opening: ReturnType<typeof useOpening>, closing: ReturnType<typeof useClosing>, pack: Schemas['ExaminedPackOut'] | undefined, reading: Reading) {
    const [found, setFound] = useState<Found | null>(null);
    const closed = pack?.cases.find(({ id, status }) => id === closing.caseId && status === 'CLOSED');
    // Stopped by the time limit. If the case is still open, the window stays and says so.
    const stopped = isStopped(closing.write) && reading.fresh && !!closed;
    const unclear = { opening: asUnclear(opening), closing: asUnclear(closing, stopped) };
    // The answers that are settled, each by its error, which is a new object every time. One answer is
    // settled once: a second time would draw the page again, and so on without end.
    const settled = useRef<{ open?: unknown; close?: unknown }>({});
    // The pack was read after the answer, so it settles what became of the request.
    useEffect(() => {
        if (!pack || !reading.fresh) {
            return;
        }
        if (unclear.opening.write.state === 'unknown' && settled.current.open !== opening.write.error) {
            settled.current.open = opening.write.error;
            setFound({ action: 'open', why: whyFor(opening.write.state), stored: pack.cases.find(({ status }) => status === 'OPEN') });
            opening.dialog.close();
            opening.write.forgetLatest();
        }
        if (unclear.closing.write.state === 'unknown' && settled.current.close !== closing.write.error) {
            settled.current.close = closing.write.error;
            setFound({ action: 'close', why: stopped ? 'stopped' : whyFor(closing.write.state), stored: closed });
            closing.dialog.close();
            closing.write.forgetLatest();
            // If the case is still open, what was typed stays for another attempt.
            if (closed) {
                closing.clear();
            }
        }
    });
    return { found, forget: () => setFound(null), unclear };
}

// In the window, while the pack is read again.
export function FindingOut({ write: { error }, reading }: { write: Write<unknown>; reading: Reading }) {
    const second = doneBefore(error);
    return (
        <Notice tone="warning" title={second ? 'Somebody was faster, or it was done before' : 'Outcome not known'} action={reading.failed ? { label: 'Read again', run: reading.again } : undefined}>
            {sentence(error)} {!second && 'This may or may not have been done.'} {reading.failed
                ? 'The pack, which shows it, could not be read either.'
                : 'The pack is being read again to find out.'}
        </Notice>
    );
}

// In the page, once it was read.
export function FoundOut({ found }: { found: Found }) {
    const place = useRef<HTMLDivElement>(null);
    useEffect(() => {
        // The window is gone, and with the new reading also the button that had opened it.
        if (document.activeElement === document.body) {
            place.current?.focus({ preventScroll: true });
        }
        place.current?.scrollIntoView({ block: 'nearest' });
    }, [found]);
    const { action, why, stored } = found;
    const lost = why === 'lost';
    const button = action === 'open' ? 'Open a case' : 'Close the case';
    return (
        <div ref={place} tabIndex={-1} className="mb-5 outline-none">
            {stored ? (
                <Notice tone="neutral" title={action === 'open' ? 'This pack has an open case' : 'This case is closed'}>
                    {action === 'close' && <p><CaseState {...stored}/></p>}
                    <p>
                        {action === 'open' ? <>Opened by <Person email={stored.openedBy}/>, <When at={stored.openedAt}/>.</>
                            : stored.closedBy && stored.closedAt && <>Closed by <Person email={stored.closedBy}/>, <When at={stored.closedAt}/>.</>}
                    </p>
                    <p>{WHY[why]}</p>
                </Notice>
            ) : (
                <Notice tone="warning" title={lost ? 'Outcome not known' : 'The pack was changed again since'}>
                    {lost && WHY.lost} {action === 'open' ? 'It shows no open case.' : 'It still shows this case as open.'} {lost && 'Your request may still be on its way.'} If
                    you still want this, use “{button}” again: it is not done twice.{action === 'close' && ' What you typed is still there.'}
                </Notice>
            )}
        </div>
    );
}
