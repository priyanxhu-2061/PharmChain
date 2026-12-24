import { useState } from 'react';
import { api, type Schemas } from '../../api/client';
import type { Reading } from '../../api/reading';
import { canSend, ReasonField, SendButton, StepDialog, useStep } from '../../components/decisions';
import { remarkMistake } from '../../components/remark';
import { useFormErrors } from '../../components/useFormErrors';

export type Action = 'accept' | 'reject' | 'cancel';

interface Words {
    button: string;
    // Of the button that sends.
    send: string;
    sending: string;
    done: string;
    // What it means for the packs.
    meaning: string;
}
const WORDS: Record<Action, Words> = {
    accept: {
        button: 'Accept', send: 'Accept', sending: 'Accepting', done: 'The packs are accepted.',
        meaning: 'Check first that every pack has arrived. All of them become your stock. This cannot be undone.',
    },
    reject: {
        button: 'Reject', send: 'Reject shipment', sending: 'Rejecting', done: 'The shipment is rejected.',
        meaning: 'All packs of this shipment go back to the stock of the sender.',
    },
    cancel: {
        button: 'Cancel shipment', send: 'Cancel shipment', sending: 'Cancelling', done: 'The shipment is cancelled.',
        meaning: 'All packs of this shipment come back to your stock.',
    },
};

// One of the decisions about a shipment, with a write and a window of its own.
export function useDecision(id: string, action: Action) {
    const [reason, setReason] = useState('');
    const body = action === 'accept' ? undefined : { reason: reason.trim() };
    const step = useStep<Schemas['ShipmentChangeOut']>(id, key => api('POST', `/shipments/${encodeURIComponent(id)}/${action}`, { body, key }), () => setReason(''));
    return { action, words: WORDS[action], reason, setReason, ...step, send: () => step.write.submit(body) };
}
type Decision = ReturnType<typeof useDecision>;

function DecisionForm({ decision: { action, words, reason, setReason, write, send }, packs, reading }: { decision: Decision; packs: string; reading: Reading }) {
    const { form, errors, check } = useFormErrors<'reason'>();
    const accepting = action === 'accept';
    return (
        <form ref={form} noValidate className="grid gap-4" onSubmit={event => {
            event.preventDefault();
            if (!canSend(reading, write)) {
                return;
            }
            const mistake = accepting ? undefined : remarkMistake(reason, true);
            if (check(mistake ? { reason: mistake } : {})) {
                send();
            }
        }}>
            <p>{words.meaning}</p>
            {!accepting && <ReasonField readers="The other organisation reads it." error={errors.reason} value={reason} onChange={setReason}/>}
            <SendButton reading={reading} write={write}>{write.state === 'sending' ? words.sending : accepting ? `Accept ${packs}` : words.send}</SendButton>
        </form>
    );
}

export function ActionDialog({ decision, packs, possible, reading }: { decision: Decision; packs: number; possible: boolean; reading: Reading }) {
    const { action, words } = decision;
    const some = `${packs} ${packs === 1 ? 'pack' : 'packs'}`;
    return (
        <StepDialog title={action === 'accept' ? `Accept ${some}?` : action === 'reject' ? 'Reject this shipment?' : 'Cancel this shipment?'}
            step={decision} possible={possible} done={words.done}>
            <DecisionForm decision={decision} packs={some} reading={reading}/>
        </StepDialog>
    );
}
