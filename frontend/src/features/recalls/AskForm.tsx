import { sentence } from '../../api/errors';
import { useReading } from '../../api/reading';
import type { Write } from '../../api/useWrite';
import { canSend, ReasonField, SendButton } from '../../components/decisions';
import { Details } from '../../components/Details';
import { Loading } from '../../components/Loading';
import { Notice } from '../../components/Notice';
import { remarkMistake } from '../../components/remark';
import { useFocusWhenLost } from '../../components/useFocusWhenLost';
import { useFormErrors } from '../../components/useFormErrors';
import type { Batch } from '../batches/BatchState';
import { BatchSearch } from './BatchSearch';
import { whyNoRecall } from './whyNoRecall';

export interface Asked {
    batchId: string;
    reason: string;
}

function ChosenBatch({ form: values, onChange, write, onSend }: { form: Asked; onChange: (form: Asked) => void; write: Write<unknown>; onSend: (batchNo: string) => void }) {
    const { batchId, reason } = values;
    const { value: batch, error, reading } = useReading<Batch>(batchId, ['/batches', batchId, 'to recall'], `/batches/${encodeURIComponent(batchId)}`);
    const { form, errors, check } = useFormErrors<'reason'>();
    const another = <button type="button" className="btn btn-secondary justify-self-start" onClick={() => onChange({ ...values, batchId: '' })}>Choose another batch</button>;
    if (!batch) {
        return (
            <div className="grid gap-4">
                {error && reading.failed
                    ? <Notice tone="error" title="This batch could not be read" action={{ label: 'Try again', run: reading.again }}>{sentence(error)}</Notice>
                    : <Loading/>}
                {another}
            </div>
        );
    }
    const whyNot = whyNoRecall(batch);
    return (
        <form ref={form} noValidate className="grid gap-4" onSubmit={event => {
            event.preventDefault();
            if (whyNot || !canSend(reading, write)) {
                return;
            }
            const mistake = remarkMistake(reason, true);
            if (check(mistake ? { reason: mistake } : {})) {
                onSend(batch.batchNo);
            }
        }}>
            <Details rows={[['Batch', batch.batchNo], ['Medicine', batch.brandName], ['Expires', batch.expiryDate]]}/>
            {another}
            {whyNot ? <Notice tone="warning" title="No recall can be requested">{whyNot}</Notice> : (
                <>
                    <ReasonField readers="Everyone who sees this recall reads it." error={errors.reason} value={reason} onChange={next => onChange({ ...values, reason: next })}/>
                    <p>The packs of this batch can still be shipped and sold until the regulator approves the recall.</p>
                    <SendButton reading={reading} write={write}>{write.state === 'sending' ? 'Asking' : 'Ask for the recall'}</SendButton>
                </>
            )}
        </form>
    );
}

// First the batch, chosen by hand, then the reason.
export function AskForm(props: { form: Asked; onChange: (form: Asked) => void; write: Write<unknown>; onSend: (batchNo: string) => void }) {
    const { form, onChange } = props;
    // The button that chose is gone.
    const place = useFocusWhenLost(form.batchId || 'the search');
    return (
        <div ref={place} tabIndex={-1} className="outline-none">
            {form.batchId ? <ChosenBatch key={form.batchId} {...props}/> : <BatchSearch onChoose={batchId => onChange({ ...form, batchId })}/>}
        </div>
    );
}
