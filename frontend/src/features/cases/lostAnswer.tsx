// When nobody knows what became of a request about a case, or when it came second. The answer does not
// say who was first: it may have been an earlier request of the same person. So the pack is read again,
// and the page shows what is stored now. It never says that nothing was changed.
import { useEffect, useRef, useState } from 'react';
import { ApiError, type Schemas } from '../../api/client';
import { sentence } from '../../api/errors';
import type { Reading } from '../../api/reading';
import type { Write } from '../../api/useWrite';
import type { Step } from '../../components/decisions';
import { Notice } from '../../components/Notice';
import { When } from '../../components/When';
import { type Case, CaseState } from './CaseState';
import type { useClosing, useOpening } from './decisions';
import { Person } from './Person';

const doneBefore = (error: unknown) => error instanceof ApiError && ['CASE_OPEN', 'CASE_CLOSED'].includes(error.code);

// Kept as "unknown" until the pack was read, so that no form and no refusal is shown meanwhile.
const asUnclear = <S extends Step>(step: S): S =>
    step.write.state === 'refused' && doneBefore(step.write.error) ? { ...step, write: { ...step.write, state: 'unknown' } } : step;

export interface Found {
    action: 'open' | 'close';
    lost: boolean;
    // As it was read afterwards. Without it, the request is not seen to be done.
    stored: Case | undefined;
}

export function useFindingOut(opening: ReturnType<typeof useOpening>, closing: ReturnType<typeof useClosing>, pack: Schemas['ExaminedPackOut'] | undefined, reading: Reading) {
    const [found, setFound] = useState<Found | null>(null);
    const unclear = { opening: asUnclear(opening), closing: asUnclear(closing) };
    // The pack was read after the answer, so it settles what became of the request.
    useEffect(() => {
        if (!pack || !reading.fresh) {
            return;
        }
        if (unclear.opening.write.state === 'unknown') {
            setFound({ action: 'open', lost: opening.write.state === 'unknown', stored: pack.cases.find(({ status }) => status === 'OPEN') });
            opening.dialog.close();
            opening.write.forget(undefined);
        }
        if (unclear.closing.write.state === 'unknown') {
            const stored = pack.cases.find(({ id, status }) => id === closing.caseId && status === 'CLOSED');
            setFound({ action: 'close', lost: closing.write.state === 'unknown', stored });
            closing.dialog.close();
            closing.forget();
            // If the case is still open, what was typed stays for another attempt.
            if (stored) {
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
        place.current?.scrollIntoView({ block: 'nearest' });
    }, [found]);
    const { action, lost, stored } = found;
    const why = lost ? 'The answer to your request was lost, so the pack was read again.' : 'This was done before your last request came, perhaps by an earlier one of yours.';
    const button = action === 'open' ? 'Open a case' : 'Close the case';
    return (
        <div ref={place} className="mb-5">
            {stored ? (
                <Notice tone="neutral" title={action === 'open' ? 'This pack has an open case' : 'This case is closed'}>
                    {action === 'close' && <p><CaseState {...stored}/></p>}
                    <p>
                        {action === 'open' ? <>Opened by <Person email={stored.openedBy}/>, <When at={stored.openedAt}/>.</>
                            : stored.closedBy && stored.closedAt && <>Closed by <Person email={stored.closedBy}/>, <When at={stored.closedAt}/>.</>}
                    </p>
                    <p>{why}</p>
                </Notice>
            ) : (
                <Notice tone="warning" title={lost ? 'Outcome not known' : 'The pack was changed again since'}>
                    {lost && why} {action === 'open' ? 'It shows no open case.' : 'It still shows this case as open.'} {lost && 'Your request may still be on its way.'} If
                    you still want this, use “{button}” again: it is not done twice.{action === 'close' && ' What you typed is still there.'}
                </Notice>
            )}
        </div>
    );
}
