import { Link } from 'react-router';
import { usePage } from '../../api/usePage';
import { DataTable } from '../../components/DataTable';
import { PageTitle } from '../../components/PageTitle';
import { Pager } from '../../components/Pager';
import { When } from '../../components/When';
import { PackLink } from '../packs/PackLink';
import { type Case, CaseState } from './CaseState';
import { Person } from './Person';

const FILTERS: Record<string, { name: string; empty: string }> = {
    '': { name: 'All', empty: 'No cases yet.' },
    OPEN: { name: 'Open', empty: 'No open cases.' },
    CLOSED: { name: 'Closed', empty: 'No closed cases.' },
};

const opened = ({ openedBy, openedAt }: Case) => <><p className="wrap-anywhere"><Person email={openedBy}/></p><p className="text-sm text-quiet"><When at={openedAt}/></p></>;
const closed = ({ closedBy, closedAt }: Case) =>
    closedBy && closedAt && <><p className="wrap-anywhere"><Person email={closedBy}/></p><p className="text-sm text-quiet"><When at={closedAt}/></p></>;

export function CasesPage() {
    const list = usePage<Case>('/investigations', { status: '' }, { status: Object.keys(FILTERS) });
    const now = list.filters.status;
    return (
        <>
            <PageTitle title="Cases"/>
            {/* Links, as for the direction of shipments: each has an address of its own. */}
            <nav aria-label="Which cases" className="mb-5 flex gap-1 border-b border-line">
                {Object.entries(FILTERS).map(([status, { name }]) => (
                    <Link key={status} to={status ? `/cases?status=${status}` : '/cases'} aria-current={status === now ? 'page' : undefined}
                        className={`-mb-px flex min-h-11 items-center border-b-[3px] px-4 font-medium ${status === now ? 'border-action text-action-dark' : 'border-transparent text-menu hover:bg-chosen'}`}>
                        {name}
                    </Link>
                ))}
            </nav>
            <DataTable label="Cases" list={list} rowKey={({ id }) => id} empty={FILTERS[now].empty} columns={[
                {
                    // On a phone everything stands below the code. The state always does: the addresses need the width.
                    head: 'Pack',
                    cell: each => (
                        <>
                            <PackLink code={each.unitCode} to="alerts"/>
                            <p className="wrap-anywhere">{each.brandName}</p>
                            <p className="text-sm wrap-anywhere text-quiet">Batch {each.batchNo}</p>
                            <div className="mt-1"><CaseState {...each}/></div>
                            <div className="mt-2 grid gap-2 sm:hidden">
                                <div><p className="text-sm font-medium text-quiet">Opened</p>{opened(each)}</div>
                                {each.closedAt && <div><p className="text-sm font-medium text-quiet">Closed</p>{closed(each)}</div>}
                            </div>
                        </>
                    ),
                },
                { head: 'Opened', notOnPhone: true, cell: opened },
                { head: 'Closed', notOnPhone: true, cell: closed },
            ]}/>
            <Pager list={list}/>
        </>
    );
}
