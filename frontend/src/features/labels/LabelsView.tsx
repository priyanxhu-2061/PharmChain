import { Printer } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { Schemas } from '../../api/client';
import { Dialog } from '../../components/Dialog';
import { Notice } from '../../components/Notice';
import { PageTitle } from '../../components/PageTitle';
import type { Batch } from '../batches/BatchState';
import type { Medicine } from '../medicines/useAllMedicines';
import type { Confirmation } from './confirmation';
import { LabelSheet } from './LabelSheet';

// The last question before the codes are gone.
function AllPrinted({ waiting, onYes, onNo }: { waiting: boolean; onYes: () => void; onNo: () => void }) {
    // After the window has opened, which puts the focus on its first button. The safe answer has it.
    const no = useRef<HTMLButtonElement>(null);
    useEffect(() => {
        no.current?.focus();
    }, []);
    return (
        <Dialog title="Are all labels printed?" onClose={onNo}>
            <p className="mb-5">Check that every label is on paper and can be read. The scratch codes are never shown again after this.</p>
            {waiting && (
                <p className="mb-5">
                    The ledger has not confirmed these packs yet. After "Yes" you cannot ask the ledger again here, and you cannot get
                    labels without the mark. The stock shows later whether these packs are still waiting for the ledger.
                </p>
            )}
            <div className="flex flex-wrap gap-3">
                <button type="button" className="btn" onClick={onYes}>Yes, all are printed</button>
                <button type="button" className="btn btn-secondary" ref={no} onClick={onNo}>Not yet</button>
            </div>
        </Dialog>
    );
}

// What the ledger says of the packs, above the sheet. Nothing if it had them from the start.
function LedgerNotice({ confirmation, onAskAgain }: { confirmation: Confirmation; onAskAgain: () => void }) {
    switch (confirmation.state) {
        case 'waiting':
            return (
                <Notice tone="waiting" title="The ledger has not confirmed these packs yet."
                    action={{ label: confirmation.asking ? 'Asking' : 'Ask again', run: onAskAgain }}>
                    <p>
                        Keep this page open. After five minutes an operator can settle it (<code className="font-mono text-[14.5px]">bash app.sh reconcile</code>).
                        Then press "Ask again". If you must leave, print now: every label says NOT CONFIRMED, DO NOT USE.
                    </p>
                    {confirmation.said && <p className="mt-2 font-medium">{confirmation.said}</p>}
                </Notice>
            );
        case 'confirmed-later':
            return (
                <Notice tone="success" title="The ledger has confirmed these packs.">
                    Print this sheet now. Destroy any sheet printed with the mark NOT CONFIRMED.
                </Notice>
            );
        case 'mismatch':
            return (
                <Notice tone="error" title="The answer does not fit these labels">
                    The server confirmed other packs than these. Do not use these labels, and tell the operator of MediShield.
                </Notice>
            );
        default:
            return null;
    }
}

// The one time that the scratch codes are on screen. They are handed down from the state of
// MakePacks and must be put nowhere else.
export function LabelsView({ labels, confirmation, batch, medicine, onAskAgain, onPrinted }: {
    labels: Schemas['LabelOut'][]; confirmation: Confirmation; batch: Batch; medicine: Medicine; onAskAgain: () => void; onPrinted: () => void;
}) {
    const { state } = confirmation;
    const confirmed = state === 'confirmed' || state === 'confirmed-later';
    // The button that had the focus is gone. This tells a screen reader what came instead.
    const top = useRef<HTMLDivElement>(null);
    useEffect(() => {
        top.current?.focus();
    }, [state]);
    // The state in which the question was asked. It closes when the ledger's answer changes: "Yes" was
    // meant for what was on screen then.
    const [askedIn, setAskedIn] = useState<Confirmation['state'] | null>(null);
    return (
        <>
            <div ref={top} tabIndex={-1} className="outline-none print:hidden">
                <PageTitle title={`Labels for ${labels.length} new ${labels.length === 1 ? 'pack' : 'packs'}`}>
                    <button type="button" className="btn btn-secondary" onClick={() => setAskedIn(state)}>I have printed them</button>
                    <button type="button" className="btn" onClick={() => window.print()}><Printer size={20} aria-hidden/>Print sheet</button>
                </PageTitle>
                <div className="mb-[22px] grid gap-3">
                    <LedgerNotice confirmation={confirmation} onAskAgain={onAskAgain}/>
                    <Notice tone="warning" title="These codes are shown once.">
                        {confirmed && 'Print now. '}If you leave this page first, the labels are lost and you must make new packs. A PDF of this sheet
                        holds the secret codes too: delete it once it is printed.
                    </Notice>
                </div>
            </div>
            {askedIn === state && <AllPrinted waiting={state === 'waiting'} onYes={onPrinted} onNo={() => setAskedIn(null)}/>}
            <LabelSheet labels={labels} medicine={medicine} batch={batch} confirmed={confirmed}/>
        </>
    );
}
