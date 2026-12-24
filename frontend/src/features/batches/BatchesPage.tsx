import { Plus, Search } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router';
import { api } from '../../api/client';
import { type List, usePage } from '../../api/usePage';
import { useRefreshAfter } from '../../api/useRefreshAfter';
import { useWrite } from '../../api/useWrite';
import { DataTable } from '../../components/DataTable';
import { Dialog } from '../../components/Dialog';
import { Field } from '../../components/Field';
import { LeaveWarning, unsettled } from '../../components/LeaveWarning';
import { PageTitle } from '../../components/PageTitle';
import { Pager } from '../../components/Pager';
import { useWriteDialog } from '../../components/useWriteDialog';
import { WriteResult } from '../../components/WriteResult';
import { useSession } from '../../session/useSession';
import { BatchForm, EMPTY } from './BatchForm';
import { type Batch, BatchState } from './BatchState';

function SearchByNumber({ list: { filters, setFilter } }: { list: List<Batch> }) {
    const [text, setText] = useState(filters.batchNo);
    return (
        <form role="search" className="mb-5 flex flex-wrap items-end gap-3" onSubmit={event => {
            event.preventDefault();
            setFilter('batchNo', text.trim());
        }}>
            <div className="w-full sm:w-[260px]">
                <Field label="Batch number, or a part of it">
                    {props => <input {...props} type="search" maxLength={64} value={text} onChange={event => setText(event.target.value)}/>}
                </Field>
            </div>
            <button className="btn btn-secondary"><Search size={20} aria-hidden/>Search</button>
        </form>
    );
}

function BatchList({ list }: { list: List<Batch> }) {
    return (
        <>
            {/* Drawn anew when the filter in the address changes, for instance by "back". */}
            <SearchByNumber key={list.filters.batchNo} list={list}/>
            <DataTable label="Batches" list={list} rowKey={batch => batch.id}
                empty={list.filters.batchNo ? 'No batch has this number.' : 'No batches yet.'}
                columns={[
                    {
                        head: 'Number',
                        cell: batch => <Link to={`/batches/${batch.id}`} className="inline-block min-w-[110px] wrap-anywhere font-medium text-action-dark underline">{batch.batchNo}</Link>,
                    },
                    { head: 'State', cell: batch => <BatchState batch={batch}/> },
                    { head: 'Medicine', cell: batch => batch.brandName },
                    { head: 'Made', cell: batch => <span className="whitespace-nowrap">{batch.manufactureDate}</span> },
                    { head: 'Expires', cell: batch => <span className="whitespace-nowrap">{batch.expiryDate}</span> },
                ]}/>
            <Pager list={list}/>
        </>
    );
}

// With the form for a new one.
function OwnBatches({ list }: { list: List<Batch> }) {
    const [form, setForm] = useState(EMPTY);
    const write = useWrite<Batch>(key => api('POST', '/batches', { body: form, key }));
    useRefreshAfter(write);
    const dialog = useWriteDialog(write, () => setForm(EMPTY));
    const result = <WriteResult write={write} done="The batch is registered."/>;
    return (
        <>
            <PageTitle title="Batches">
                <button type="button" className="btn" onClick={dialog.show}><Plus size={20} aria-hidden/>Register batch</button>
            </PageTitle>
            {!dialog.shown && <div className="mb-5 empty:hidden">{result}</div>}
            <BatchList list={list}/>
            {dialog.shown && (
                <Dialog title="Register batch" onClose={dialog.hide}>
                    <BatchForm form={form} onChange={setForm} sending={write.state === 'sending'} onSend={() => write.submit(form)}/>
                    <div className="mt-4 empty:hidden">{result}</div>
                </Dialog>
            )}
            <LeaveWarning reason={unsettled(write)}/>
        </>
    );
}

export function BatchesPage() {
    const { user } = useSession();
    const list = usePage<Batch>('/batches', { batchNo: '' });
    return user.role === 'MANUFACTURER' ? <OwnBatches list={list}/> : <><PageTitle title="Batches"/><BatchList list={list}/></>;
}
