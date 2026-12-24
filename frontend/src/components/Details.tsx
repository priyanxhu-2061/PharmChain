import type { ReactNode } from 'react';

// Names and values of one thing, below each other.
export function Details({ rows }: { rows: [string, ReactNode][] }) {
    return (
        <dl className="border border-line bg-white">
            {rows.map(([name, value]) => (
                <div key={name} className="grid gap-x-4 border-b border-line-soft px-4 py-3 last:border-0 sm:grid-cols-[180px_1fr]">
                    <dt className="text-sm font-medium text-quiet">{name}</dt>
                    <dd className="min-w-0 wrap-anywhere">{value}</dd>
                </div>
            ))}
        </dl>
    );
}
