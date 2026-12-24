import type { List } from '../api/usePage';

export function Pager({ list: { page, hasNext, goTo } }: { list: Pick<List<unknown>, 'page' | 'hasNext' | 'goTo'> }) {
    return (
        <div className="mt-[14px] flex items-center gap-4 text-sm text-quiet">
            <span aria-live="polite">Page {page}</span>
            {(page > 1 || hasNext) && (
                <>
                    <button type="button" className="btn btn-secondary" disabled={page === 1} onClick={() => goTo(page - 1)}>Previous</button>
                    <button type="button" className="btn btn-secondary" disabled={!hasNext} onClick={() => goTo(page + 1)}>Next</button>
                </>
            )}
        </div>
    );
}
