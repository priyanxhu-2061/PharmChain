import { type ReactNode, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';
import type { List } from '../../api/usePage';
import { type Column, DataTable } from '../../components/DataTable';
import { Field } from '../../components/Field';
import { Pager } from '../../components/Pager';
import { PackLink } from '../packs/PackLink';
import { PACK_STATES, type Pack, PackState } from '../packs/PackState';

// The number of the chosen batch. The API filters by ID, and only the rows of the list name the
// number, so it is remembered from the last row that did.
function useBatchNumber(id: string, rows: Pack[] | undefined) {
    const [numbers, setNumbers] = useState<Record<string, string>>({});
    const unknown = rows?.filter(({ batchId }) => !(batchId in numbers));
    if (unknown?.length) {
        setNumbers({ ...numbers, ...Object.fromEntries(unknown.map(({ batchId, batchNo }) => [batchId, batchNo])) });
    }
    return numbers[id];
}

function Filters({ list: { filters, setFilter }, batchNo }: { list: List<Pack>; batchNo: string | undefined }) {
    // What chose the batch, or took it away, is gone from the page. The focus goes to what says so.
    const place = useRef<HTMLDivElement>(null);
    const before = useRef(filters.batch_id);
    useEffect(() => {
        if (before.current !== filters.batch_id && document.activeElement === document.body) {
            place.current?.focus({ preventScroll: true });
        }
        before.current = filters.batch_id;
    }, [filters.batch_id]);
    return (
        <div className="mb-5 flex flex-wrap items-end gap-x-4 gap-y-3">
            <div className="w-full sm:w-[210px]">
                <Field label="State">
                    {props => (
                        <select {...props} value={filters.status} onChange={event => setFilter('status', event.target.value)}>
                            <option value="">All states</option>
                            {Object.entries(PACK_STATES).map(([status, { name }]) => <option key={status} value={status}>{name}</option>)}
                        </select>
                    )}
                </Field>
            </div>
            <div ref={place} tabIndex={-1} className="min-w-0 outline-none">{filters.batch_id ? (
                <div className="flex min-w-0 flex-wrap items-center gap-x-4 gap-y-2">
                    <p className="min-w-0 wrap-anywhere font-medium">{batchNo ? `Only batch ${batchNo}` : 'Only one batch'}</p>
                    <button type="button" className="btn btn-secondary" onClick={() => setFilter('batch_id', '')}>Show all batches</button>
                </div>
            ) : <p className="text-sm text-quiet sm:pb-3">To see one batch only, choose its number in the list.</p>}</div>
        </div>
    );
}

// The stock of an organisation, or of all for the regulator. "select" is the first column, for
// those who ship; "remark" says more about a row; "children" stand above the table.
export function StockList({ list, select, remark, holder, children }: {
    list: List<Pack>; select?: Column<Pack>; remark?: (pack: Pack) => ReactNode; holder?: Column<Pack>; children?: ReactNode;
}) {
    const { filters } = list;
    const batchNo = useBatchNumber(filters.batch_id, list.rows);
    const onlyBatch = (id: string) => `/stock?${new URLSearchParams({ ...(filters.status && { status: filters.status }), batch_id: id })}`;
    const state = (pack: Pack) => (
        <>
            <PackState pack={pack}/>
            {remark && <span className="mt-1 block max-w-[240px] text-sm text-quiet empty:hidden">{remark(pack)}</span>}
        </>
    );
    return (
        <>
            <Filters list={list} batchNo={batchNo}/>
            {children}
            <DataTable label="Stock" list={list} rowKey={({ unitCode }) => unitCode}
                empty={filters.status || filters.batch_id ? 'No pack fits these filters.' : 'No packs yet.'}
                columns={[
                    ...(select ? [select] : []),
                    // On a phone the state stands below the code. Two columns do not fit beside each other there.
                    { head: 'Pack', cell: pack => <><PackLink code={pack.unitCode}/><div className="sm:hidden">{state(pack)}</div></> },
                    { head: 'State', notOnPhone: true, cell: state },
                    { head: 'Medicine', cell: ({ brandName }) => <span className="inline-block min-w-[140px] wrap-anywhere">{brandName}</span> },
                    {
                        head: 'Batch',
                        cell: ({ batchId, batchNo }) => (
                            <span className="inline-block min-w-[140px] wrap-anywhere">
                                {filters.batch_id ? batchNo : (
                                    <Link to={onlyBatch(batchId)} aria-label={`${batchNo}, show only this batch`} className="inline-block py-[11px] text-action-dark underline sm:py-0">{batchNo}</Link>
                                )}
                            </span>
                        ),
                    },
                    { head: 'Expires', cell: ({ expiryDate }) => <span className="whitespace-nowrap">{expiryDate}</span> },
                    ...(holder ? [holder] : []),
                ]}/>
            <Pager list={list}/>
        </>
    );
}
