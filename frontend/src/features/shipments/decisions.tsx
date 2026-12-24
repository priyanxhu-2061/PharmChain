import { useState } from 'react';
import { api, type Schemas } from '../../api/client';
import { useRefreshAfter } from '../../api/useRefreshAfter';
import { useWrite } from '../../api/useWrite';
import { Field } from '../../components/Field';
import { remarkMistake } from '../../components/remark';
import { useFormErrors } from '../../components/useFormErrors';
import { useWriteDialog, WriteDialog } from '../../components/WriteDialog';

export type Action = 'accept' | 'reject' | 'cancel';
export const ACTIONS: Action[] = ['accept', 'reject', 'cancel'];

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
    const write = useWrite<Schemas['ShipmentChangeOut']>(key => api('POST', `/shipments/${encodeURIComponent(id)}/${action}`, { body, key }));
    useRefreshAfter(write);
    const dialog = useWriteDialog(write, () => setReason(''));
    return { action, words: WORDS[action], reason, setReason, write, dialog, send: () => write.submit(body) };
}
type Decision = ReturnType<typeof useDecision>;

function DecisionForm({ decision: { action, words, reason, setReason, write, send }, packs }: { decision: Decision; packs: string }) {
    const { form, errors, check } = useFormErrors<'reason'>();
    const accepting = action === 'accept';
    return (
        <form ref={form} noValidate className="grid gap-4" onSubmit={event => {
            event.preventDefault();
            const mistake = accepting ? undefined : remarkMistake(reason, true);
            if (check(mistake ? { reason: mistake } : {})) {
                send();
            }
        }}>
            <p>{words.meaning}</p>
            {!accepting && (
                <Field label="Reason" hint="1 to 500 characters. The other organisation reads it." error={errors.reason}>
                    {props => <textarea {...props} rows={4} value={reason} onChange={event => setReason(event.target.value)}/>}
                </Field>
            )}
            <button className="btn">{write.state === 'sending' ? words.sending : accepting ? `Accept ${packs}` : words.send}</button>
        </form>
    );
}

// "possible": the shipment as last read still allows it. If not, the form goes, and what became of
// the request stays in the page.
export function ActionDialog({ decision, packs, possible }: { decision: Decision; packs: number; possible: boolean }) {
    const { action, words, write, dialog } = decision;
    const some = `${packs} ${packs === 1 ? 'pack' : 'packs'}`;
    const shown = dialog.shown && (possible || write.state === 'sending' || write.state === 'unknown');
    return (
        <WriteDialog title={action === 'accept' ? `Accept ${some}?` : action === 'reject' ? 'Reject this shipment?' : 'Cancel this shipment?'}
            write={write} dialog={{ ...dialog, shown }} done={words.done}>
            <DecisionForm decision={decision} packs={some}/>
        </WriteDialog>
    );
}
