import type { Schemas } from '../../api/client';
import { usePage } from '../../api/usePage';
import { DataTable } from '../../components/DataTable';
import { PageTitle } from '../../components/PageTitle';
import { Pager } from '../../components/Pager';
import { When } from '../../components/When';
import { CaseOpen } from '../cases/CaseState';
import { PackLink } from '../packs/PackLink';
import { FindCheck } from './FindCheck';
import { Severity } from './Severity';
import { shortFor } from './texts';

type Alerted = Schemas['AlertedPackOut'];

const reasons = ({ rules }: Alerted) => <ul className="grid gap-1">{rules.map(rule => <li key={rule}>{shortFor(rule)}</li>)}</ul>;

export function AlertsPage() {
    const list = usePage<Alerted>('/alerts');
    return (
        <>
            <PageTitle title="Alerts"/>
            <FindCheck/>
            <p className="mb-3">Packs whose checks gave a reason to look. The most severe come first.</p>
            <DataTable label="Packs with alerts" list={list} rowKey={({ unitCode }) => unitCode} empty="No alerts." columns={[
                { head: 'Severity', notOnPhone: true, cell: ({ severity }) => <Severity severity={severity}/> },
                {
                    // On a phone everything stands below the code: the columns do not fit beside it.
                    head: 'Pack',
                    cell: pack => (
                        <>
                            <div className="sm:hidden"><Severity severity={pack.severity}/></div>
                            <PackLink code={pack.unitCode} to="alerts"/>
                            <p className="wrap-anywhere">{pack.brandName} {pack.strength}</p>
                            <p className="text-sm wrap-anywhere text-quiet">Batch {pack.batchNo}</p>
                            {pack.caseOpen && <div className="mt-1"><CaseOpen/></div>}
                            <div className="mt-2 grid gap-1 sm:hidden">
                                {reasons(pack)}
                                <p className="text-sm text-quiet">Last seen <When at={pack.lastSeenAt}/></p>
                            </div>
                        </>
                    ),
                },
                { head: 'Reasons', notOnPhone: true, cell: reasons },
                { head: 'Last seen', notOnPhone: true, cell: ({ lastSeenAt }) => <When at={lastSeenAt}/> },
            ]}/>
            <Pager list={list}/>
        </>
    );
}
