import type { ReactNode } from 'react';
import { sentence } from '../api/errors';
import type { List } from '../api/usePage';
import { Loading } from './Loading';
import { Notice } from './Notice';

export interface Column<T> {
    head: string;
    cell: (row: T) => ReactNode;
    // For codes, which are compared letter by letter.
    mono?: boolean;
    // Only for a screen reader, above a column that explains itself.
    hideHead?: boolean;
    // Not on a phone, where another column shows the same.
    notOnPhone?: boolean;
}

// The four states of a list. "list" is what usePage gives; a list without pages leaves out the last two.
export function DataTable<T>({ label, columns, rowKey, list, empty }: {
    label: string; columns: Column<T>[]; rowKey: (row: T) => string | number;
    list: Pick<List<T>, 'rows' | 'loading' | 'error' | 'reload'> & Partial<Pick<List<T>, 'page' | 'goTo'>>; empty: string;
}) {
    const { rows, loading, error, reload, page = 1, goTo } = list;
    return (
        <>
            {error && (
                <div className="mb-5">
                    <Notice tone="error" title="The newest data could not be read" action={{ label: 'Try again', run: reload }}>
                        {sentence(error)}
                    </Notice>
                </div>
            )}
            {loading && <Loading/>}
            {rows?.length === 0 && (
                <div className="border border-line bg-white px-4 py-8 text-center text-quiet">
                    <p>{page > 1 ? 'This page is empty.' : empty}</p>
                    {page > 1 && goTo && (
                        <button type="button" className="btn btn-secondary mt-3" onClick={() => goTo(1)}>Go to page 1</button>
                    )}
                </div>
            )}
            {!!rows?.length && (
                // Wide tables scroll in here, not the page. tabIndex lets the keyboard scroll it.
                <div role="region" aria-label={label} tabIndex={0} className="overflow-x-auto border border-line bg-white">
                    <table aria-label={label} className="w-full border-collapse">
                        <thead>
                            <tr className="border-b border-line">
                                {columns.map(({ head, hideHead, notOnPhone }) => (
                                    <th key={head} scope="col" className={`relative px-4 py-3 text-left text-sm font-medium whitespace-nowrap text-quiet ${notOnPhone ? 'max-sm:hidden' : ''}`}>
                                        {hideHead ? <span className="sr-only">{head}</span> : head}
                                    </th>
                                ))}
                            </tr>
                        </thead>
                        <tbody>
                            {rows.map(row => (
                                <tr key={rowKey(row)} className="border-b border-line-soft last:border-0">
                                    {columns.map(({ head, cell, mono, notOnPhone }) => (
                                        <td key={head} className={`px-4 py-[15px] ${mono ? 'font-mono text-[14.5px]' : ''} ${notOnPhone ? 'max-sm:hidden' : ''}`}>{cell(row)}</td>
                                    ))}
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            )}
        </>
    );
}
