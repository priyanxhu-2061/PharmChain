// A step that somebody else may take, or make impossible, at the same time: accepting a shipment,
// approving a recall, suspending an organisation. It is offered only on data that is newer than the
// last answer, and never while the outcome of another one is open.
import { type ReactNode, useEffect } from 'react';
import type { Answer } from '../api/client';
import { noteAnswer, type Reading } from '../api/reading';
import { useRefreshAfter } from '../api/useRefreshAfter';
import { useWrite, type Write, type WriteOptions } from '../api/useWrite';
import { Field } from './Field';
import { Notice } from './Notice';
import { inWords, MOST } from './remark';
import type { FieldError } from './useFormErrors';
import { useFocusWhenLost } from './useFocusWhenLost';
import { useWriteDialog, WriteDialog } from './WriteDialog';

export const isBusy = ({ state }: Write<unknown>) => state === 'sending' || state === 'unknown';

// The write and the window of one step. "subject": what it changes, as given to useReading.
export function useStep<T>(subject: string, send: (key: string) => Promise<Answer<T>>, clearForm: () => void, { openAtFirst, ...options }: WriteOptions & { openAtFirst?: boolean } = {}) {
    const write = useWrite<T>(key => send(key).finally(() => noteAnswer(subject)), options);
    useRefreshAfter(write);
    const dialog = useWriteDialog(write, clearForm, openAtFirst);
    return { write, dialog };
}
export type Step = ReturnType<typeof useStep>;

// Several steps about one thing, on its own page. "allowed": what the thing itself, as last read,
// allows this user.
export function useSteps<Name extends string>(steps: Record<Name, Step>, reading: Reading, pending: boolean, allowed: (name: Name) => boolean) {
    const names = Object.keys(steps) as Name[];
    // Nobody may accept and reject at once.
    const possible = (name: Name) => allowed(name) && names.every(other => other === name || !isBusy(steps[other].write));
    const offered = reading.fresh ? names.filter(possible) : [];
    // The button that had the focus goes with the last step.
    const top = useFocusWhenLost(offered.length > 0);
    return {
        possible, offered, top,
        waiting: pending || (!reading.fresh && names.some(name => steps[name].write.state === 'pending')),
        lookAgain() {
            // Old answers and their windows go. An unknown outcome stays until it is known.
            for (const { write, dialog } of Object.values<Step>(steps)) {
                if (!isBusy(write)) {
                    write.reset();
                    dialog.hide?.();
                }
            }
            reading.again();
        },
    };
}

// "possible": the step still is, as last read. If not, the form goes, and what became of the request
// stays in the page.
export function StepDialog({ step: { write, dialog }, possible, ...rest }: {
    step: Step; possible: boolean; title: string; done: string; about?: string; unclear?: ReactNode; words?: Record<string, string>; children: ReactNode;
}) {
    const over = !possible && !isBusy(write);
    // For good: it must not come back by itself if the step is possible again later.
    const { shown, close } = dialog;
    useEffect(() => {
        if (over && shown) {
            close();
        }
    });
    return <WriteDialog write={write} dialog={{ ...dialog, shown: shown && !over }} impossible={over} {...rest}/>;
}

export const canSend = (reading: Reading, { state }: Write<unknown>) => reading.fresh || state === 'sending';

// The button that sends the form of a step. The form must ask canSend as well, because of Enter.
export function SendButton({ reading, write, children }: { reading: Reading; write: Write<unknown>; children: ReactNode }) {
    const ready = canSend(reading, write);
    return (
        <>
            {!ready && reading.failed && (
                <Notice tone="error" title="The newest state could not be read" action={{ label: 'Read again', run: reading.again }}>
                    Nothing can be sent until it has been read again.
                </Notice>
            )}
            {/* Not "disabled": after a refusal it has the focus. */}
            <button className="btn" aria-disabled={!ready}>{children}</button>
        </>
    );
}

export function ReasonField({ readers, error, value, onChange, most = MOST }: { readers: string; error?: FieldError; value: string; onChange: (value: string) => void; most?: number }) {
    return (
        <Field label="Reason" hint={`1 to ${inWords(most)} characters. ${readers}`} error={error}>
            {props => <textarea {...props} rows={4} value={value} onChange={event => onChange(event.target.value)}/>}
        </Field>
    );
}
