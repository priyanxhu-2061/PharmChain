import { useState } from 'react';
import { api, type Schemas } from '../../api/client';
import type { Reading } from '../../api/reading';
import { canSend, ReasonField, SendButton, StepDialog, useStep } from '../../components/decisions';
import { Field } from '../../components/Field';
import { remarkMistake } from '../../components/remark';
import { useFormErrors } from '../../components/useFormErrors';
import type { Recall } from './RecallState';

const path = (id: string, action: string) => `/recalls/${encodeURIComponent(id)}/${action}`;
type Changed = Schemas['RecallChangeOut'];

export function useApproval(id: string) {
    const [typed, setTyped] = useState('');
    return { typed, setTyped, ...useStep<Changed>(id, key => api('POST', path(id, 'approve'), { key }), () => setTyped('')) };
}

export function useRejection(id: string) {
    const [reason, setReason] = useState('');
    const body = { reason: reason.trim() };
    const step = useStep<Changed>(id, key => api('POST', path(id, 'reject'), { body, key }), () => setReason(''));
    return { reason, setReason, ...step, send: () => step.write.submit(body) };
}

interface Props<Decision> {
    decision: Decision;
    recall: Recall;
    possible: boolean;
    reading: Reading;
}

function ApproveForm({ decision: { typed, setTyped, write }, recall: { batchNo }, reading }: Omit<Props<ReturnType<typeof useApproval>>, 'possible'>) {
    const { form, errors, check } = useFormErrors<'typed'>();
    return (
        <form ref={form} noValidate className="grid gap-4" onSubmit={event => {
            event.preventDefault();
            if (canSend(reading, write) && check(typed.trim() === batchNo ? {} : { typed: 'This is not the number of the batch. Type it exactly as above.' })) {
                write.submit(undefined);
            }
        }}>
            <p>The packs of batch <strong className="font-semibold wrap-anywhere whitespace-pre-wrap">{batchNo}</strong> cannot be shipped, accepted or sold any more, whoever holds them. No new packs can be made. This cannot be undone.</p>
            <Field label="Batch number" hint="Type it to confirm." error={errors.typed}>
                {props => <input {...props} autoComplete="off" autoCapitalize="off" spellCheck={false} value={typed} onChange={event => setTyped(event.target.value)}/>}
            </Field>
            <SendButton reading={reading} write={write}>{write.state === 'sending' ? 'Approving' : 'Approve recall'}</SendButton>
        </form>
    );
}

export function ApproveDialog({ possible, ...props }: Props<ReturnType<typeof useApproval>>) {
    return (
        <StepDialog title="Approve this recall?" step={props.decision} possible={possible} done="The recall is approved.">
            <ApproveForm {...props}/>
        </StepDialog>
    );
}

function RejectForm({ decision: { reason, setReason, write, send }, reading }: Omit<Props<ReturnType<typeof useRejection>>, 'possible'>) {
    const { form, errors, check } = useFormErrors<'reason'>();
    return (
        <form ref={form} noValidate className="grid gap-4" onSubmit={event => {
            event.preventDefault();
            const mistake = remarkMistake(reason, true);
            if (canSend(reading, write) && check(mistake ? { reason: mistake } : {})) {
                send();
            }
        }}>
            <p>The packs of this batch can be shipped and sold as before. A new recall can be requested later.</p>
            <ReasonField readers="The manufacturer reads it." error={errors.reason} value={reason} onChange={setReason}/>
            <SendButton reading={reading} write={write}>{write.state === 'sending' ? 'Rejecting' : 'Reject recall'}</SendButton>
        </form>
    );
}

export function RejectDialog({ possible, ...props }: Props<ReturnType<typeof useRejection>>) {
    return (
        <StepDialog title="Reject this recall?" step={props.decision} possible={possible} done="The recall is rejected.">
            <RejectForm {...props}/>
        </StepDialog>
    );
}
