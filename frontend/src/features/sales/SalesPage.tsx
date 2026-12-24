import { Check } from 'lucide-react';
import { useState } from 'react';
import { api, type Schemas } from '../../api/client';
import { noteAnswer } from '../../api/reading';
import { readUnitCode } from '../../api/unitCode';
import { useHandedOver } from '../../api/useHandedOver';
import { usePage } from '../../api/usePage';
import { useRefreshAfter } from '../../api/useRefreshAfter';
import { useWrite } from '../../api/useWrite';
import { DataTable } from '../../components/DataTable';
import { LeaveWarning, unsettled } from '../../components/LeaveWarning';
import { PageTitle } from '../../components/PageTitle';
import { Pager } from '../../components/Pager';
import { StatusBadge, WaitingForLedger } from '../../components/StatusBadge';
import { When } from '../../components/When';
import { WriteResult } from '../../components/WriteResult';
import { PackCodeForm } from '../packs/PackCodeForm';
import { PackLink } from '../packs/PackLink';
import { PackToSell } from './PackToSell';

type Made = Schemas['SaleChangeOut'];
type Sale = Schemas['SaleOut'];

const state = ({ pending }: Sale) => pending ? <WaitingForLedger/> : <StatusBadge tone="plain" icon={Check}>Sold</StatusBadge>;

function SaleList() {
    const list = usePage<Sale>('/sales');
    return (
        <>
            <h2 className="mt-9 mb-3 text-[19px] font-semibold">Sales of your organisation</h2>
            <DataTable label="Sales" list={list} rowKey={({ unitCode }) => unitCode} empty="No sales yet." columns={[
                { head: 'Pack', cell: sale => <><PackLink code={sale.unitCode}/><div className="sm:hidden">{state(sale)}</div></> },
                { head: 'State', notOnPhone: true, cell: state },
                { head: 'Sold', cell: ({ soldAt }) => <When at={soldAt}/> },
                { head: 'Medicine', cell: ({ brandName }) => <span className="inline-block min-w-[140px] wrap-anywhere">{brandName}</span> },
                { head: 'Batch', cell: ({ batchNo }) => <span className="inline-block min-w-[110px] wrap-anywhere">{batchNo}</span> },
            ]}/>
            <Pager list={list}/>
        </>
    );
}

export function SalesPage() {
    // From the stock. Anyone could have put it there, so it is read like a scanned one.
    const handed = useHandedOver('code');
    const [code, setCode] = useState(() => handed && readUnitCode(handed));
    const body = { unitCode: code ?? '' };
    const write = useWrite<Made>(key => api<Made>('POST', '/sales', { body, key }).finally(() => noteAnswer(body.unitCode)));
    useRefreshAfter(write);
    // Once for each answer: the pack is sold or on its way to it, and the next one can be scanned.
    const { data } = write;
    const [last, setLast] = useState<Made>();
    if (data && data !== last) {
        setLast(data);
        setCode(null);
    }
    const goOn = (next: string | null) => {
        write.reset();
        setCode(next);
    };
    return (
        <>
            <LeaveWarning reason={unsettled(write)}/>
            <PageTitle title="Sales"/>
            {code ? (
                <PackToSell key={code} code={code} write={write} onSell={() => write.submit(body)} onOther={() => goOn(null)}/>
            ) : (
                <>
                    <PackCodeForm button="Show pack" startHere onFound={goOn}/>
                    <div className="mt-5 max-w-[560px] empty:hidden"><WriteResult write={write} done="The pack is sold." about={data?.unitCode}/></div>
                </>
            )}
            <SaleList/>
        </>
    );
}
