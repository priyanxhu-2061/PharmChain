import { useEffect, useState } from 'react';
import { api, type Schemas } from '../../api/client';
import { useRefreshAfter } from '../../api/useRefreshAfter';
import { useWrite } from '../../api/useWrite';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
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

// A clock that only counts, to tell which of two things came first. For each shipment: when a
// decision was last answered. What was read before that may be out of date, so nothing is offered
// on it, also after the page was left and opened again.
let clock = 0;
export const tick = () => ++clock;
const lastAnswer = new Map<string, number>();
export const isNewerThanAnswers = (id: string, begun: number) => begun > (lastAnswer.get(id) ?? 0);

// One of the decisions about a shipment, with a write and a window of its own.
export function useDecision(id: string, action: Action) {
    const [reason, setReason] = useState('');
    const body = action === 'accept' ? undefined : { reason: reason.trim() };
    const write = useWrite<Schemas['ShipmentChangeOut']>(key =>
        api<Schemas['ShipmentChangeOut']>('POST', `/shipments/${encodeURIComponent(id)}/${action}`, { body, key }).finally(() => void lastAnswer.set(id, tick())));
    useRefreshAfter(write);
    const dialog = useWriteDialog(write, () => setReason(''));
    return { action, words: WORDS[action], reason, setReason, write, dialog, send: () => write.submit(body) };
}
type Decision = ReturnType<typeof useDecision>;

// How the shipment was read. "fresh": after the last answer.
export interface Reading {
    fresh: boolean;
    failed: boolean;
    again: () => void;
}

function DecisionForm({ decision: { action, words, reason, setReason, write, send }, packs, reading }: { decision: Decision; packs: string; reading: Reading }) {
    const { form, errors, check } = useFormErrors<'reason'>();
    const accepting = action === 'accept';
    const sending = write.state === 'sending';
    const ready = reading.fresh || sending;
    return (
        <form ref={form} noValidate className="grid gap-4" onSubmit={event => {
            event.preventDefault();
            if (!ready) {
                return;
            }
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
            {!ready && reading.failed && (
                <Notice tone="error" title="The newest state could not be read" action={{ label: 'Read again', run: reading.again }}>
                    Nothing can be sent until this shipment has been read again.
                </Notice>
            )}
            {/* Not "disabled": after a refusal it has the focus. */}
            <button className="btn" aria-disabled={!ready}>{sending ? words.sending : accepting ? `Accept ${packs}` : words.send}</button>
        </form>
    );
}

// "possible": the shipment as last read still allows it. If not, the form goes, and what became of
// the request stays in the page.
export function ActionDialog({ decision, packs, possible, reading }: { decision: Decision; packs: number; possible: boolean; reading: Reading }) {
    const { action, words, write, dialog } = decision;
    const some = `${packs} ${packs === 1 ? 'pack' : 'packs'}`;
    const over = !possible && write.state !== 'sending' && write.state !== 'unknown';
    // For good: it must not come back by itself if the action is possible again later.
    const { shown, close } = dialog;
    useEffect(() => {
        if (over && shown) {
            close();
        }
    });
    return (
        <WriteDialog title={action === 'accept' ? `Accept ${some}?` : action === 'reject' ? 'Reject this shipment?' : 'Cancel this shipment?'}
            write={write} dialog={{ ...dialog, shown: shown && !over }} done={words.done}>
            <DecisionForm decision={decision} packs={some} reading={reading}/>
        </WriteDialog>
    );
}
