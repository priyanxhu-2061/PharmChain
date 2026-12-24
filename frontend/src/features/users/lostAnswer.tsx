// When the answer to a change is lost. The API takes these changes without a key, so a repeat is a new
// change: it could undo what another admin has decided since. Nothing here is repeated blindly.
import { useEffect, useRef } from 'react';
import { sentence } from '../../api/errors';
import type { Reading } from '../../api/reading';
import { canSendAgain, type Write } from '../../api/useWrite';
import { Notice } from '../../components/Notice';
import { SIGNED_IN_ANEW } from '../../components/WriteResult';
import { type Action, type Member, WORDS } from './actions';

const whatHappened = (error: unknown) => canSendAgain(error) ? SIGNED_IN_ANEW : sentence(error);

// Rights and activation: the list shows them, so it is read again.
export function FindingOut({ email, write, reading }: { email: string; write: Write<unknown>; reading: Reading }) {
    return (
        <Notice tone="warning" title="Outcome not known" action={reading.failed ? { label: 'Read again', run: reading.again } : undefined}>
            <p className="font-medium">{email}</p>
            {whatHappened(write.error)} This may or may not have been done. {reading.failed
                ? 'The list of users, which shows it, could not be read either.'
                : 'The list of users is being read again to find out.'}
        </Notice>
    );
}

export interface Found {
    // As it was asked for.
    member: Member;
    action: Exclude<Action, 'password'>;
    // As it was read afterwards.
    now: Member | undefined;
}

// What the list showed. The user decides what follows, on the fresh row.
export function FoundOut({ found }: { found: Found }) {
    const place = useRef<HTMLDivElement>(null);
    // The row may be far down on a phone.
    useEffect(() => {
        place.current?.scrollIntoView({ block: 'nearest' });
    }, [found]);
    const { member: { email }, action, now } = found;
    const { change, done, notDone } = WORDS[action];
    const inForce = !!now && Object.entries(change).every(([name, value]) => now[name as keyof Member] === value);
    return (
        <div ref={place} className="mb-5">
            {inForce ? (
                <Notice tone="success" title={done(email)}>The answer to your request was lost, so the list was read again. It shows this.</Notice>
            ) : (
                <Notice tone="warning" title={now ? notDone(email) : `${email} is not in the list any more.`}>
                    The answer to your request was lost, so the list was read again. Your change was not done, or another admin has changed this account since.
                    {now && ' If you still want it, use the button in the row.'}
                </Notice>
            )}
        </div>
    );
}

// The list does not show a password. Only the user can say what is to be done.
export function PasswordNotKnown({ email, own, write, onDiscard }: { email: string; own: boolean; write: Write<unknown>; onDiscard: () => void }) {
    return (
        <Notice tone="warning" title="Outcome not known">
            <p>{whatHappened(write.error)} It is not known whether {own ? 'your new password' : `the new password of ${email}`} is set.</p>
            {own && <p className="mt-2">Sign in with the new password, for example in a private window: that shows whether it was set.</p>}
            <p className="mt-2">Setting it again replaces whatever password is there now, also one that another admin has set since.</p>
            <div className="mt-3 flex flex-wrap gap-3">
                <button type="button" className="btn btn-secondary" onClick={write.retry}>Set it again</button>
                <button type="button" className="btn btn-secondary" onClick={onDiscard}>Discard</button>
            </div>
        </Notice>
    );
}
