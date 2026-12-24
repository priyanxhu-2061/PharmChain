import { Truck } from 'lucide-react';
import { useId, useRef, useState } from 'react';
import { api, type Schemas } from '../../api/client';
import type { List } from '../../api/usePage';
import { useRefreshAfter } from '../../api/useRefreshAfter';
import { useWrite } from '../../api/useWrite';
import { LeaveWarning, unsettled } from '../../components/LeaveWarning';
import { PageTitle } from '../../components/PageTitle';
import { useWriteDialog, WriteDialog } from '../../components/WriteDialog';
import { useSession } from '../../session/useSession';
import type { Pack } from '../packs/PackState';
import { MOST_PACKS, whyNotShipped } from '../shipments/routes';
import { type NewShipment, NO_RECEIVER, ShipForm } from '../shipments/ShipForm';
import { SelectAll } from './SelectAll';
import { StockList } from './StockList';

type Made = Schemas['ShipmentChangeOut'];

// The stock of an organisation that ships. "holds": the state that its packs leave from. The
// selection belongs to the page and not to the list, so it lasts while the list changes.
export function ShippingStock({ list, holds }: { list: List<Pack>; holds: string }) {
    const { user } = useSession();
    const [selected, setSelected] = useState<string[]>([]);
    const [form, setForm] = useState(NO_RECEIVER);
    // Sorted, so that the same packs are the same content whatever the order they were ticked in.
    const unitCodes = [...selected].sort();
    const body: NewShipment = { toMsp: form.toMsp, unitCodes, note: form.note.trim() || null };
    const write = useWrite<Made>(key => api('POST', '/shipments', { body, key }), {
        // After a rejection the same packs can go to the same receiver again.
        spentWhenPending: true,
    });
    useRefreshAfter(write);
    const { state, data } = write;
    const dialog = useWriteDialog(write, () => {
        setForm(NO_RECEIVER);
        // An operator must check these packs. They are not offered for a second shipment.
        if (state === 'unknown') {
            setSelected([]);
        }
    });
    // Once for each answer: these packs are on their way, or may be.
    const [last, setLast] = useState<Made>();
    if (data && data !== last) {
        setLast(data);
        setSelected([]);
    }

    // What was sent must stay what is selected until its outcome is known.
    const fixed = state === 'sending' || state === 'unknown';
    const full = selected.length >= MOST_PACKS;
    const fullId = useId();
    const whyNot = (pack: Pack) => whyNotShipped(pack, user.mspId, holds);
    const toggle = (code: string) =>
        setSelected(now => now.includes(code) ? now.filter(each => each !== code) : now.length < MOST_PACKS ? [...now, code] : now);

    // Those of this page that can be selected, and those that are and have changed since.
    const here = (list.rows ?? []).filter(pack => selected.includes(pack.unitCode) || !whyNot(pack)).map(({ unitCode }) => unitCode);
    const count = useRef<HTMLDivElement>(null);
    function remove(code: string) {
        toggle(code);
        if (selected.length === 1) {
            dialog.hide?.();
        }
    }
    const lost = selected.length
        ? `You have selected ${selected.length} ${selected.length === 1 ? 'pack' : 'packs'} and not shipped them. If you leave this page, the selection is lost.` : null;

    const checkbox = (pack: Pack) => {
        const { unitCode } = pack;
        const checked = selected.includes(unitCode);
        const reason = whyNot(pack);
        return (
            // The label makes the target large enough for a finger.
            <label className="-m-3 grid size-11 cursor-pointer place-items-center has-disabled:cursor-not-allowed">
                <input type="checkbox" className="size-5 accent-action" checked={checked}
                    aria-label={`Select pack ${unitCode}${reason ? `. ${reason}` : ''}`}
                    aria-describedby={full && !checked && !reason ? fullId : undefined}
                    // A ticked pack that has changed since can still be taken out.
                    disabled={fixed || (!checked && (full || reason !== null))} onChange={() => toggle(unitCode)}/>
            </label>
        );
    };

    return (
        <>
            <PageTitle title="Stock">
                {/* Not "disabled": after a shipment that would take the focus away. */}
                <button type="button" className="btn" aria-disabled={!selected.length} onClick={() => selected.length && dialog.show()}>
                    <Truck size={20} aria-hidden/>Ship selected
                </button>
            </PageTitle>
            <WriteDialog title={`Ship ${selected.length} ${selected.length === 1 ? 'pack' : 'packs'}`} write={write} dialog={dialog} done="The shipment is made.">
                <ShipForm form={form} unitCodes={unitCodes} onChange={setForm} onRemove={remove} sending={state === 'sending'} onSend={() => write.submit(body)}/>
            </WriteDialog>
            <StockList list={list} remark={whyNot} select={{
                head: 'Select', cell: checkbox,
                headCell: <SelectAll here={here} selected={selected} onChange={setSelected} fixed={fixed} fullId={fullId}/>,
            }}>
                <div className="mb-3 flex min-h-[46px] flex-wrap items-center gap-x-4 gap-y-2">
                    <div aria-live="polite" ref={count} tabIndex={-1} className="outline-none">
                        <p className="font-medium">{selected.length} of {MOST_PACKS} selected</p>
                        {full && <p id={fullId}>One shipment takes at most {MOST_PACKS} packs. Ship these first, or take some out.</p>}
                    </div>
                    {selected.length > 0 && !fixed && <button type="button" className="btn btn-secondary" onClick={() => {
                        // This button goes.
                        count.current?.focus();
                        setSelected([]);
                    }}>Clear</button>}
                </div>
            </StockList>
            <LeaveWarning reason={unsettled(write) ?? lost}/>
        </>
    );
}
