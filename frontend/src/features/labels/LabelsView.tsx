import { Printer } from 'lucide-react';
import { useEffect, useRef } from 'react';
import type { Schemas } from '../../api/client';
import { Notice } from '../../components/Notice';
import { PageTitle } from '../../components/PageTitle';
import type { Batch } from '../batches/BatchState';
import type { Medicine } from '../medicines/useAllMedicines';
import { LabelSheet } from './LabelSheet';

// The one time that the scratch codes are on screen. They are handed down from the state of
// MakePacks and must be put nowhere else.
export function LabelsView({ labels, confirmed, batch, medicine, onPrinted }: {
    labels: Schemas['LabelOut'][]; confirmed: boolean; batch: Batch; medicine: Medicine; onPrinted: () => void;
}) {
    // The button that had the focus is gone. This tells a screen reader what came instead.
    const top = useRef<HTMLDivElement>(null);
    useEffect(() => top.current?.focus(), []);
    return (
        <>
            <div ref={top} tabIndex={-1} className="outline-none print:hidden">
                <PageTitle title={`Labels for ${labels.length} new ${labels.length === 1 ? 'pack' : 'packs'}`}>
                    <button type="button" className="btn btn-secondary" onClick={onPrinted}>I have printed them</button>
                    <button type="button" className="btn" onClick={() => window.print()}><Printer size={20} aria-hidden/>Print sheet</button>
                </PageTitle>
                <div className="mb-[22px] grid gap-3">
                    {!confirmed && (
                        <Notice tone="waiting" title="The ledger has not confirmed these packs yet.">
                            Every label says NOT CONFIRMED, DO NOT USE. Print them now all the same, and look at the stock later. Once these packs no
                            longer wait for the ledger there, they are registered. If they are gone from the stock, they were not made: destroy the labels.
                        </Notice>
                    )}
                    <Notice tone="warning" title="These codes are shown once.">
                        Print now. If you leave this page first, the labels are lost and you must make new packs. A PDF of this sheet
                        holds the secret codes too: delete it once it is printed.
                    </Notice>
                </div>
            </div>
            <LabelSheet labels={labels} medicine={medicine} batch={batch} confirmed={confirmed}/>
        </>
    );
}
