import type { ReactNode } from 'react';
import { Link, useParams } from 'react-router';
import { ApiError } from '../../api/client';
import { sentence } from '../../api/errors';
import { useReading } from '../../api/reading';
import { useSteps } from '../../components/decisions';
import { Details } from '../../components/Details';
import { LeaveWarning, unsettled } from '../../components/LeaveWarning';
import { Loading } from '../../components/Loading';
import { Notice } from '../../components/Notice';
import { PageTitle } from '../../components/PageTitle';
import { When } from '../../components/When';
import { useSession } from '../../session/useSession';
import { useOrganisationName } from '../organisations/useOrganisations';
import { ApproveDialog, RejectDialog, useApproval, useRejection } from './decisions';
import { type Recall, RecallState } from './RecallState';

function RecallDetails({ recall }: { recall: Recall }) {
    const nameOf = useOrganisationName();
    const { batchId, batchNo, brandName, medicineCode, requestedBy, requestedAt, decidedAt, reason, decisionReason, pending } = recall;
    const text = (value: string) => <span className="whitespace-pre-line">{value}</span>;
    const rows: [string, ReactNode][] = [
        ['State', <RecallState recall={recall}/>],
        ['Batch', batchNo],
        ['Medicine', brandName],
        ['Medicine code', medicineCode],
        ['Packs', <Link to={`/stock?batch_id=${batchId}`} className="font-medium text-action-dark underline">Show the packs of this batch in the stock</Link>],
        ['Requested by', nameOf(requestedBy)],
        ['Requested', <When at={requestedAt}/>],
        ['Reason of the request', text(reason)],
    ];
    if (decidedAt) {
        rows.push(['Decided', <When at={decidedAt}/>]);
    }
    if (decisionReason) {
        rows.push([pending ? 'Reason of the rejection, not on the ledger yet' : 'Reason of the rejection', text(decisionReason)]);
    }
    return <Details rows={rows}/>;
}

function OneRecall({ id }: { id: string }) {
    const { user } = useSession();
    const { value: recall, error, isFetching, reading } = useReading<Recall>(id, ['/recalls', id], `/recalls/${encodeURIComponent(id)}`);
    const approve = useApproval(id);
    const reject = useRejection(id);
    // A read that failed says nothing, unless the recall is gone.
    const gone = error instanceof ApiError && error.status === 404;
    const { possible, offered, waiting, lookAgain, top } = useSteps({ approve, reject }, reading, !!recall?.pending, () =>
        user.role === 'REGULATOR' && !!recall && !gone && recall.status === 'OPEN' && !recall.pending);

    return (
        <>
            <LeaveWarning reason={unsettled(approve.write, reject.write)}/>
            <div ref={top} tabIndex={-1} className="outline-none">
                <PageTitle title={recall ? `Recall of batch ${recall.batchNo}` : 'Recall'}>
                    {offered.includes('approve') && <button type="button" className="btn" onClick={approve.dialog.show}>Approve recall</button>}
                    {offered.includes('reject') && <button type="button" className="btn btn-secondary" onClick={reject.dialog.show}>Reject</button>}
                </PageTitle>
            </div>
            {error && reading.failed && (
                <div className="mb-5">
                    <Notice tone="error" title={recall ? 'The newest data could not be read' : 'This recall could not be read'} action={{ label: 'Try again', run: reading.again }}>
                        {sentence(error)} <Link to="/recalls" className="font-medium text-action-dark underline">All recalls</Link>
                    </Notice>
                </div>
            )}
            {waiting && (
                <div className="mb-5">
                    <Notice tone="waiting" title="Waiting for ledger" action={{ label: 'Look again', run: lookAgain }}>
                        A change of this recall is not settled yet. Until then nobody can approve or reject it.
                    </Notice>
                </div>
            )}
            {recall && approve.write.state !== 'pending' && <ApproveDialog decision={approve} recall={recall} possible={possible('approve')} reading={reading}/>}
            {recall && reject.write.state !== 'pending' && <RejectDialog decision={reject} recall={recall} possible={possible('reject')} reading={reading}/>}
            {recall?.status === 'OPEN' && !recall.pending && user.role === 'MANUFACTURER' && <p className="mb-5">The regulator decides about this recall. Until then the packs can still be shipped and sold.</p>}
            {recall?.status === 'APPROVED' && <p className="mb-5 font-medium">Do not ship, accept or sell packs of this batch. The ledger refuses it.</p>}
            {recall ? <RecallDetails recall={recall}/> : isFetching && <Loading/>}
        </>
    );
}

export function RecallPage() {
    const { id = '' } = useParams();
    // Another recall starts anew: the requests of this one belong to it alone.
    return <OneRecall key={id} id={id}/>;
}
