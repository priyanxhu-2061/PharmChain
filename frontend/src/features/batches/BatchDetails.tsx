import type { ReactNode } from 'react';
import { Notice } from '../../components/Notice';
import type { Medicine } from '../medicines/useAllMedicines';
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
            <dl className="border border-line bg-white">
                {rows.map(([name, value]) => (
                    <div key={name} className="grid gap-x-4 border-b border-line-soft px-4 py-3 last:border-0 sm:grid-cols-[180px_1fr]">
                        <dt className="text-sm font-medium text-quiet">{name}</dt>
                        <dd className="min-w-0 wrap-anywhere">{value}</dd>
                    </div>
                ))}
            </dl>
        </>
    );
}
