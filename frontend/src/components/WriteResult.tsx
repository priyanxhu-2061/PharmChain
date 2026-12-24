import { useEffect, useRef } from 'react';
import { sentence } from '../api/errors';
import { canSendAgain, operatorDecides, type Write } from '../api/useWrite';
import { Notice } from './Notice';

// In place of "sign in to go on", which is still on screen after the sign-in.
export const SIGNED_IN_ANEW = 'Your sign-in had ended or changed.';

interface Props {
    write: Write<unknown>;
    done: string;
    // The form is on screen, and its own button sends again: "Send again" would send what the form
    // held before.
    inForm?: boolean;
    // After an outcome for the operator, when the user has noted it. Without it the result is cleared.
    onNoted?: () => void;
    // Which one of several it is about.
    about?: string;
    // How to find out, for a write that may be sent twice.
    unclear?: string;
    // For a change that the list cannot show as waiting.
    onLookAgain?: () => void;
}

// What became of a write, for every form alike. "done" says what is now true.
export function WriteResult(props: Props) {
    // On a phone the end of a long form is often below what can be seen.
    const place = useRef<HTMLDivElement>(null);
    const { state, error } = props.write;
    useEffect(() => {
        place.current?.scrollIntoView({ block: 'nearest' });
    }, [state, error]);
    return state === 'idle' || state === 'sending' ? null : <div ref={place}><Outcome {...props}/></div>;
}

function Outcome({ write: { state, error, perhapsDone, retry, reset }, done, inForm, onNoted = reset, about, unclear, onLookAgain }: Props) {
    const named = about && <p className="font-medium wrap-anywhere">{about}</p>;
    switch (state) {
        case 'committed':
            return <Notice tone="success" title={done}>{named}</Notice>;
        case 'pending':
            return (
                <Notice tone="waiting" title="Waiting for ledger" action={onLookAgain && { label: 'Look again', run: onLookAgain }}>
                    {named}
                    The ledger has not confirmed this yet. Do not enter it again: the list shows when it is settled.
                </Notice>
            );
        case 'refused':
            if (perhapsDone) {
                return (
                    <Notice tone="warning" title="This exists already">
                        The answer to your earlier attempt was lost, but it was most likely done. Look for it in the list before you enter it again.
                    </Notice>
                );
            }
            return (
                <Notice tone="error" title="Not done" action={canSendAgain(error) && !inForm ? { label: 'Send again', run: retry } : undefined}>
                    {named}
                    {canSendAgain(error) ? `${SIGNED_IN_ANEW} Once you are signed in, ${inForm ? 'use the button of the form again' : 'send this again'}.` : sentence(error)}
                </Notice>
            );
        case 'unknown':
            // The server would repeat this answer for ever, so there is nothing to ask it. The notice
            // goes only when the user says so.
            if (operatorDecides(error)) {
                return (
                    <Notice tone="warning" title="Outcome not known" action={{ label: 'I have noted this', run: onNoted }}>{named}{sentence(error)}</Notice>
                );
            }
            return (
                <Notice tone="warning" title="Outcome not known" action={{ label: 'Ask again', run: retry }}>
                    {named}
                    {canSendAgain(error) ? SIGNED_IN_ANEW : sentence(error)} This may or may not have been done. {unclear ?? 'Ask again to find out: it is not done twice.'}
                </Notice>
            );
        default:
            return null;
    }
}
