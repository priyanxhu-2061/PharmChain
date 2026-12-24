import { useState } from 'react';
import type { List } from '../api/usePage';

export function Pager({ list: { page, hasNext, goTo } }: { list: Pick<List<unknown>, 'page' | 'hasNext' | 'goTo'> }) {
    // Once shown, the buttons stay: while a page is read nobody knows whether there is a next one,
    // and a button that disappears or is disabled takes the keyboard's focus with it.
    const [shown, setShown] = useState(false);
    if (!shown && (page > 1 || hasNext)) {
        setShown(true);
    }
    const button = (label: string, wanted: number, possible: boolean) => (
        <button type="button" className="btn btn-secondary" aria-disabled={!possible} onClick={() => possible && goTo(wanted)}>{label}</button>
    );
    return (
        <div className="mt-[14px] flex items-center gap-4 text-sm text-quiet">
            <span aria-live="polite">Page {page}</span>
            {shown && button('Previous', page - 1, page > 1)}
            {shown && button('Next', page + 1, hasNext)}
        </div>
    );
}
