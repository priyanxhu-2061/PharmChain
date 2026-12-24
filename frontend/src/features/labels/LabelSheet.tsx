import { memo } from 'react';
import type { Schemas } from '../../api/client';
import { qrSvg } from './qrSvg';

type LabelData = Schemas['LabelOut'];
interface SheetProps {
    labels: LabelData[];
    medicine: Pick<Schemas['MedicineOut'], 'strength' | 'dosageForm'>;
    batch: Pick<Schemas['BatchOut'], 'brandName' | 'batchNo' | 'expiryDate'>;
    // False while the ledger has not confirmed the packs. Every label then says so.
    confirmed: boolean;
}
const ON_ONE_SHEET = 10;

function Label({ label: { unitCode, qrText, scratchCode }, medicine, batch, confirmed }: Omit<SheetProps, 'labels'> & { label: LabelData }) {
    return (
        <li className="label">
            <div className="flex gap-[3mm]">
                <div className="shrink-0">
                    {qrSvg(qrText, `QR code of pack ${unitCode}`)}
                    {!confirmed && <p className="mt-[1mm] w-[34mm] border-2 text-center text-[11.5px] leading-[1.15] font-semibold">NOT CONFIRMED, <span className="whitespace-nowrap">DO NOT USE</span></p>}
                </div>
                <div className="min-w-0">
                    <p className="label-line text-[16px] font-semibold">{batch.brandName}</p>
                    <p className="label-line">{medicine.strength} {medicine.dosageForm}</p>
                    <p className="label-line">Batch {batch.batchNo}</p>
                    <p>Expires {batch.expiryDate}</p>
                    {/* Two groups of 13, which are easier to compare than 26 letters in a row. */}
                    <p className="font-mono text-[11px]">
                        <span className="block">{unitCode.slice(0, 13)}</span><span className="block">{unitCode.slice(13)}</span>
                    </p>
                    <div className="mt-[1.5mm] w-fit rounded border-[1.5px] px-2 py-[2px] text-[11px]">
                        <p>Scratch code</p>
                        <p className="font-mono text-[16px] font-semibold tracking-[1px]">{scratchCode}</p>
                    </div>
                </div>
            </div>
            <p className="label-line text-[10.5px]">Check this pack at {qrText.split('#')[0]}</p>
        </li>
    );
}

// memo: a hundred QR codes take time to draw, and the page around them is drawn often.
export const LabelSheet = memo(function LabelSheet({ labels, ...shared }: SheetProps) {
    const sheets = Array.from({ length: Math.ceil(labels.length / ON_ONE_SHEET) }, (_, at) =>
        labels.slice(at * ON_ONE_SHEET, (at + 1) * ON_ONE_SHEET));
    return sheets.map((onSheet, at) => (
        <ul key={at} className="sheet" aria-label={`Sheet ${at + 1} of ${sheets.length}`}>
            {onSheet.map(label => <Label key={label.unitCode} label={label} {...shared}/>)}
        </ul>
    ));
});
