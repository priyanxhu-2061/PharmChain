import { PackagePlus } from 'lucide-react';
import { useId, useState } from 'react';
import { api, type Schemas } from '../../api/client';
import { useRefreshAfter } from '../../api/useRefreshAfter';
import { useWrite } from '../../api/useWrite';
import { Dialog } from '../../components/Dialog';
import { Field } from '../../components/Field';
import { LeaveWarning, unsettled } from '../../components/LeaveWarning';
import { Notice } from '../../components/Notice';
import { PageTitle } from '../../components/PageTitle';
import { useFormErrors } from '../../components/useFormErrors';
import { useWriteDialog } from '../../components/useWriteDialog';
import { WriteResult } from '../../components/WriteResult';
import { BatchDetails } from '../batches/BatchDetails';
import { type Batch, whyNoPacks } from '../batches/BatchState';
import type { Medicine } from '../medicines/useAllMedicines';
import { LabelsView } from './LabelsView';

const UNPRINTED = 'The labels are not marked as printed. If you leave this page, they are lost: their scratch codes are never shown again, and you must make new packs.';
type Group = Schemas['UnitGroupOut'];

function CountForm({ count, onChange, sending, onSend }: { count: string; onChange: (count: string) => void; sending: boolean; onSend: () => void }) {
    const { form, errors, check } = useFormErrors<'count'>();
    return (
        <form ref={form} noValidate className="grid gap-4" onSubmit={event => {
            event.preventDefault();
            const wanted = /^\d{1,3}$/.test(count) ? Number(count) : 0;
            if (check(wanted >= 1 && wanted <= 100 ? {} : { count: 'Enter a whole number from 1 to 100.' })) {
                onSend();
            }
        }}>
            <p>Each pack gets a label with a scratch code. The codes are shown once, right after this step. Have a printer ready.</p>
            <Field label="Number of packs" hint="1 to 100" error={errors.count}>
                {props => <input {...props} type="number" min={1} max={100} step={1} value={count} onChange={event => onChange(event.target.value)}/>}
            </Field>
            <button className="btn" disabled={sending}>{sending ? 'Making packs' : 'Make packs'}</button>
        </form>
    );
}

// The answer to a repeated request: the packs are there, but the first answer held their codes.
function LostLabels({ group: { unitCodes, status, message }, onMakeNew, onClose }: { group: Group; onMakeNew: () => void; onClose: () => void }) {
    const one = unitCodes.length === 1;
    const settled = status === 'COMMITTED';
    return (
        <>
            <Notice tone="warning" title={settled ? `${unitCodes.length} ${one ? 'pack was' : 'packs were'} made, but the labels are lost` : 'Waiting for ledger, and the labels are lost'}>
                {!settled && <p>The ledger has not confirmed {one ? 'this pack' : `these ${unitCodes.length} packs`} yet. The stock shows when it is settled.</p>}
                <p>The first answer did not arrive, and it held the scratch codes. {one ? 'This pack' : 'These packs'} cannot be labelled any more. Make new packs.</p>
                {message && <p className="mt-2 text-sm text-quiet">Answer of the server: {message}</p>}
                <ul className="mt-2 font-mono text-[14.5px]">{unitCodes.map(code => <li key={code} className="wrap-anywhere">{code}</li>)}</ul>
            </Notice>
            <div className="my-5 flex flex-wrap gap-3">
                <button type="button" className="btn" onClick={onMakeNew}>Make new packs</button>
                <button type="button" className="btn btn-secondary" onClick={onClose}>Back to the batch</button>
            </div>
        </>
    );
}

// The page of one batch for its manufacturer, with one set of new packs and their labels. The
// labels are in the state of this component and nowhere else. onFinished must remove it.
export function MakePacks({ batch, medicine, again, askAtOnce, onReload, onFinished }: {
    batch: Batch; medicine: Medicine; again: boolean; askAtOnce: boolean; onReload: () => void; onFinished: (askAtOnce: boolean) => void;
}) {
    const [count, setCount] = useState('');
    const write = useWrite<Group>(key => api('POST', `/batches/${batch.id}/units`, { body: { count: Number(count) }, key }));
    useRefreshAfter(write);
    const reason = whyNoPacks(batch);
    const reasonId = useId();
    const dialog = useWriteDialog(write, () => undefined, askAtOnce && !reason);
    const { state, data: group } = write;
    const result = <WriteResult write={write} done=""/>;

    return (
        <>
            <LeaveWarning reason={group?.labels ? UNPRINTED : unsettled(write)}/>
            {group?.labels ? (
                <LabelsView labels={group.labels} confirmed={state === 'committed'} batch={batch} medicine={medicine} onPrinted={() => onFinished(false)}/>
            ) : (
                <>
                    <PageTitle title={`Batch ${batch.batchNo}`}>
                        {!group && (
                            // After a finished set the focus starts here, because the button that had it is gone.
                            <button type="button" className="btn" autoFocus={again} disabled={!!reason} aria-describedby={reason ? reasonId : undefined} onClick={dialog.show}>
                                <PackagePlus size={20} aria-hidden/>Make packs
                            </button>
                        )}
                    </PageTitle>
                    {reason && <p id={reasonId} className="mb-5">{reason}</p>}
                    {group && <LostLabels group={group} onMakeNew={() => onFinished(true)} onClose={() => onFinished(false)}/>}
                    {!dialog.shown && !group && <div className="mb-5 empty:hidden">{result}</div>}
                    <BatchDetails batch={batch} medicine={medicine} onReload={onReload}/>
                </>
            )}
            {dialog.shown && (
                <Dialog title="Make packs" onClose={dialog.hide}>
                    {/* No form while the outcome is not known: another number would make a second set. */}
                    {state === 'unknown' ? result : (
                        <>
                            <CountForm count={count} onChange={setCount} sending={state === 'sending'} onSend={() => write.submit({ count: Number(count) })}/>
                            <div className="mt-4 empty:hidden">{result}</div>
                        </>
                    )}
                </Dialog>
            )}
        </>
    );
}
