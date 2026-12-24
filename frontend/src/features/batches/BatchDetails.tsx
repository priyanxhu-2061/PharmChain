import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { Details } from '../../components/Details';
import { Notice } from '../../components/Notice';
import type { Medicine } from '../medicines/useAllMedicines';
import { whyNoRecall } from '../recalls/whyNoRecall';
import { type Batch, BatchState } from './BatchState';

export function BatchDetails({ batch, medicine, onReload }: { batch: Batch; medicine: Medicine; onReload: () => void }) {
    const rows: [string, ReactNode][] = [
        ['State', <BatchState batch={batch}/>],
        ['Medicine', batch.brandName],
        ['Generic name', medicine.genericName],
        ['Strength', `${medicine.strength} ${medicine.dosageForm}`],
        ['Medicine code', batch.medicineCode],
        ['Manufactured', batch.manufactureDate],
        ['Expires', batch.expiryDate],
        ['Packs', <Link to={`/stock?batch_id=${batch.id}`} className="font-medium text-action-dark underline">Show the packs of this batch in the stock</Link>],
        // Handed over in the router's state, because it is used only once.
        ['Recall', whyNoRecall(batch) ?? <Link to="/recalls" state={{ batchId: batch.id }} className="font-medium text-action-dark underline">Ask for a recall</Link>],
    ];
    return (
        <>
            {batch.pending && (
                <div className="mb-5">
                    <Notice tone="waiting" title="Waiting for ledger" action={{ label: 'Look again', run: onReload }}>
                        A change of this batch is not settled yet.
                    </Notice>
                </div>
            )}
            <Details rows={rows}/>
        </>
    );
}
