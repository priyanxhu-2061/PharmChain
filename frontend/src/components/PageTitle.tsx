import type { ReactNode } from 'react';

// The heading of a page and of its browser tab, with the page's main buttons beside it.
export function PageTitle({ title, children }: { title: string; children?: ReactNode }) {
    return (
        <div className="mb-6 flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
            <title>{`${title} - MediShield`}</title>
            <h1 className="min-w-0 wrap-anywhere text-[28px] leading-tight font-semibold">{title}</h1>
            {children && <div className="flex flex-wrap gap-3">{children}</div>}
        </div>
    );
}
