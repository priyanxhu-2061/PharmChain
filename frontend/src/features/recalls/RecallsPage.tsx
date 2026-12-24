import { TriangleAlert } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router';
import { api, type Schemas } from '../../api/client';
import { useHandedOver } from '../../api/useHandedOver';
import { usePage } from '../../api/usePage';
import { DataTable } from '../../components/DataTable';
import { useStep } from '../../components/decisions';
import { LeaveWarning, unsettled } from '../../components/LeaveWarning';
import { PageTitle } from '../../components/PageTitle';
import { Pager } from '../../components/Pager';
import { When } from '../../components/When';
import { WriteDialog } from '../../components/WriteDialog';
import { useSession } from '../../session/useSession';
import { useOrganisationName } from '../organisations/useOrganisations';
import { AskForm, type Asked } from './AskForm';
import { type Recall, RecallState } from './RecallState';

function RecallList({ empty }: { empty: string }) {
    const list = usePage<Recall>('/recalls');
    const nameOf = useOrganisationName();
    return (
        <>
            <DataTable label="Recalls" list={list} rowKey={({ id }) => id} empty={empty} columns={[
                {
                    head: 'Batch',
                    cell: ({ id, batchNo }) => <Link to={`/recalls/${id}`} className="inline-block min-w-[110px] py-[11px] wrap-anywhere font-medium text-action-dark underline sm:py-0">{batchNo}</Link>,
                },
                { head: 'State', cell: recall => <RecallState recall={recall}/> },
                { head: 'Medicine', cell: ({ brandName }) => <span className="inline-block min-w-[140px] wrap-anywhere">{brandName}</span> },
                { head: 'Requested by', cell: ({ requestedBy }) => nameOf(requestedBy) },
                { head: 'Requested on', cell: ({ requestedAt }) => <When at={requestedAt}/> },
                { head: 'Decided on', cell: ({ decidedAt }) => decidedAt && <When at={decidedAt}/> },
            ]}/>
            <Pager list={list}/>
        </>
    );
}

// For those who may ask for one. The batch may come from its own page.
function AskAndList() {
    const handed = useHandedOver('batchId');
    const [form, setForm] = useState<Asked>({ batchId: handed ?? '', reason: '' });
    // For the notices in the page, once the window is closed.
    const [askedFor, setAskedFor] = useState('');
    const body = { batchId: form.batchId, reason: form.reason.trim() };
    const step = useStep<Schemas['RecallChangeOut']>(form.batchId, key => api('POST', '/recalls', { body, key }), () => setForm({ batchId: '', reason: '' }), {
        openAtFirst: handed !== null,
        // After a rejection the same batch can be asked for again, with the same words.
        spentWhenPending: true,
    });
    const { write, dialog } = step;
    return (
        <>
            <LeaveWarning reason={unsettled(write)}/>
            <PageTitle title="Recalls">
                <button type="button" className="btn" onClick={dialog.show}><TriangleAlert size={20} aria-hidden/>Ask for a recall</button>
            </PageTitle>
            <WriteDialog title="Ask for a recall" write={write} dialog={dialog} done="The recall is requested. The regulator decides about it." about={`Batch ${askedFor}`}>
                <AskForm form={form} onChange={setForm} write={write} onSend={batchNo => {
                    setAskedFor(batchNo);
                    write.submit(body);
                }}/>
            </WriteDialog>
            <RecallList empty="No recalls yet."/>
        </>
    );
}

export function RecallsPage() {
    const { user } = useSession();
    if (user.role === 'MANUFACTURER' || user.role === 'REGULATOR') {
        return <AskAndList/>;
    }
    return (
        <>
            <PageTitle title="Recalls"/>
            <p className="mb-5">Do not ship, accept or sell packs of these batches. The ledger refuses it.</p>
            {/* The API gives these roles nothing else. */}
            <RecallList empty="No batch is recalled."/>
        </>
    );
}
