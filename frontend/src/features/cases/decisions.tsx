import { useId, useState } from 'react';
import { api } from '../../api/client';
import type { Reading } from '../../api/reading';
import { canSend, ReasonField, SendButton, StepDialog, useStep } from '../../components/decisions';
import { remarkMistake } from '../../components/remark';
import { type FieldError, useFormErrors } from '../../components/useFormErrors';
import { type Decision, DECISIONS } from '../alerts/texts';
import type { Case } from './CaseState';
import { FindingOut } from './lostAnswer';

// Notes in backend/app/schemas/review.py.
const MOST_NOTES = 2000;

// Neither request takes an Idempotency-Key: a pack has one open case, and a case is closed once. After
// an unclear answer the pack is read again (lostAnswer.tsx).

export const useOpening = (code: string) => useStep<Case>(code, () => api('POST', '/investigations', { body: { unitCode: code } }), () => {});

const NOTHING: { decision: Decision | null; notes: string } = { decision: null, notes: '' };

export function useClosing(code: string) {
    // The case that the window was opened for. Another one may be open by the time it is sent.
    const [caseId, setCaseId] = useState('');
    const [form, setForm] = useState(NOTHING);
    const body = { decision: form.decision, notes: form.notes.trim() };
    const clear = () => setForm(NOTHING);
    const step = useStep<Case>(code, () => api('POST', `/investigations/${encodeURIComponent(caseId)}/close`, { body }), clear);
    return {
        ...step, caseId, form, setForm, clear,
        send: () => step.write.submit({ caseId, ...body }),
        forget: () => step.write.forget({ caseId, ...body }),
        show(id: string) {
            if (id !== caseId) {
                clear();
                setCaseId(id);
            }
            step.dialog.show();
        },
    };
}

interface Props {
    possible: boolean;
    reading: Reading;
}

// The writes given here are "unknown" also if the case was opened or closed before (useFindingOut).
export function OpenDialog({ opening, possible, reading }: Props & { opening: ReturnType<typeof useOpening> }) {
    const { write } = opening;
    return (
        <StepDialog title="Open a case?" step={opening} possible={possible} done="You have opened a case." unclear={<FindingOut write={write} reading={reading}/>}>
            <form noValidate className="grid gap-4" onSubmit={event => {
                event.preventDefault();
                if (canSend(reading, write)) {
                    write.submit(undefined);
                }
            }}>
                <p>A case shows the other users of the regulator that somebody examines this pack. For the pack and its buyer nothing changes.</p>
                <SendButton reading={reading} write={write}>{write.state === 'sending' ? 'Opening' : 'Open the case'}</SendButton>
            </form>
        </StepDialog>
    );
}

function DecisionField({ value, error, onChange }: { value: Decision | null; error?: FieldError; onChange: (decision: Decision) => void }) {
    const id = useId();
    // As in Field: the message goes as soon as something is chosen.
    const [answered, setAnswered] = useState<FieldError>();
    const text = error !== answered && error?.text;
    return (
        // The group and not a button has the mistake, and so the focus.
        <div role="radiogroup" tabIndex={-1} aria-labelledby={`${id}-name`} aria-describedby={text ? `${id}-error` : undefined} aria-invalid={text ? true : undefined}>
            <p id={`${id}-name`} className="mb-1 text-sm font-medium">Decision</p>
            <div className={`rounded-md border ${text ? 'border-bad' : 'border-edge'}`}>
                {(Object.entries(DECISIONS) as [Decision, typeof DECISIONS[Decision]][]).map(([decision, { name, meaning }]) => (
                    <div key={decision} className="flex gap-3 border-b border-line-soft px-3 last:border-0">
                        <input type="radio" id={`${id}-${decision}`} name={id} value={decision} checked={value === decision} aria-describedby={`${id}-${decision}-meaning`}
                            className="mt-[14px] size-5 shrink-0 accent-action" onChange={() => {
                                setAnswered(error);
                                onChange(decision);
                            }}/>
                        <div className="min-w-0 py-[10px]">
                            <label htmlFor={`${id}-${decision}`} className="block cursor-pointer font-medium">{name}</label>
                            <p id={`${id}-${decision}-meaning`} className="text-sm text-quiet">{meaning}</p>
                        </div>
                    </div>
                ))}
            </div>
            {text && <p id={`${id}-error`} className="mt-1 text-sm font-medium text-bad">{text}</p>}
        </div>
    );
}

function CloseForm({ closing: { write, form: values, setForm, send }, reading }: { closing: ReturnType<typeof useClosing>; reading: Reading }) {
    const { form, errors, check } = useFormErrors<'decision' | 'notes'>();
    const { decision, notes } = values;
    return (
        <form ref={form} noValidate className="grid gap-4" onSubmit={event => {
            event.preventDefault();
            if (canSend(reading, write) && check({ decision: decision ? '' : 'Choose a decision.', notes: remarkMistake(notes, true, MOST_NOTES) ?? '' })) {
                send();
            }
        }}>
            <p>All open alerts of this pack are settled with the case, also one that came in since you last looked. A closed case cannot be changed.</p>
            <DecisionField value={decision} error={errors.decision} onChange={next => setForm({ ...values, decision: next })}/>
            <ReasonField most={MOST_NOTES} readers="Other users of the regulator read it." error={errors.notes} value={notes} onChange={next => setForm({ ...values, notes: next })}/>
            <SendButton reading={reading} write={write}>{write.state === 'sending' ? 'Closing' : 'Close the case'}</SendButton>
        </form>
    );
}

export function CloseDialog({ closing, possible, reading }: Props & { closing: ReturnType<typeof useClosing> }) {
    const { write } = closing;
    return (
        <StepDialog title="Close the case?" step={closing} possible={possible} done="You have closed the case."
            about={write.state === 'committed' ? 'The alerts that were settled with it are listed below.' : undefined}
            unclear={<FindingOut write={write} reading={reading}/>}
            // If another request closed the case meanwhile, lostAnswer.tsx says so once the pack was read.
            words={{ CONFLICT: `This took too long and was stopped. This request changed nothing. ${closing.dialog.shown && possible ? 'What you typed is still here. Try again in a moment.' : ''}` }}>
            <CloseForm closing={closing} reading={reading}/>
        </StepDialog>
    );
}
