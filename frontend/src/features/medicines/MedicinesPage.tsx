import { Plus } from 'lucide-react';
import { useState } from 'react';
import { api } from '../../api/client';
import { usePage } from '../../api/usePage';
import { useRefreshAfter } from '../../api/useRefreshAfter';
import { useWrite } from '../../api/useWrite';
import { DataTable } from '../../components/DataTable';
import { Dialog } from '../../components/Dialog';
import { LeaveWarning, unsettled } from '../../components/LeaveWarning';
import { PageTitle } from '../../components/PageTitle';
import { Pager } from '../../components/Pager';
import { useWriteDialog } from '../../components/useWriteDialog';
import { WriteResult } from '../../components/WriteResult';
import { EMPTY, MedicineForm } from './MedicineForm';
import type { Medicine } from './useAllMedicines';

export function MedicinesPage() {
    const list = usePage<Medicine>('/medicines');
    const [form, setForm] = useState(EMPTY);
    // The API takes no key here. The code can exist only once, so nothing is added twice.
    const write = useWrite<Medicine>(() => api('POST', '/medicines', { body: form }));
    useRefreshAfter(write);
    const dialog = useWriteDialog(write, () => setForm(EMPTY));
    const result = <WriteResult write={write} done="The medicine is added."/>;

    return (
        <>
            <PageTitle title="Medicines">
                <button type="button" className="btn" onClick={dialog.show}><Plus size={20} aria-hidden/>Add medicine</button>
            </PageTitle>
            {!dialog.shown && <div className="mb-5 empty:hidden">{result}</div>}
            <DataTable label="Medicines" list={list} rowKey={medicine => medicine.id} empty="No medicines yet."
                columns={[
                    { head: 'Code', cell: medicine => medicine.code },
                    { head: 'Brand name', cell: medicine => medicine.brandName },
                    { head: 'Generic name', cell: medicine => medicine.genericName },
                    { head: 'Strength', cell: medicine => medicine.strength },
                    { head: 'Dosage form', cell: medicine => medicine.dosageForm },
                ]}/>
            <Pager list={list}/>
            {dialog.shown && (
                <Dialog title="Add medicine" onClose={dialog.hide}>
                    <MedicineForm form={form} onChange={setForm} sending={write.state === 'sending'} onSend={() => write.submit(form, form.code.trim())}/>
                    <div className="mt-4 empty:hidden">{result}</div>
                </Dialog>
            )}
            <LeaveWarning reason={unsettled(write)}/>
        </>
    );
}
