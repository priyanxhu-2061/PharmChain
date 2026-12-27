import type { ReactNode } from 'react';
import type { Check } from './ask';
import { dayOf } from './dates';
import { TEXTS } from './texts';

// Names and values below each other.
export const Rows = ({ rows }: { rows: [string, ReactNode][] }) => (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
        {rows.map(([name, value]) => (
            <div key={name} className="contents">
                <dt className="text-quiet">{name}</dt>
                <dd className="min-w-0 font-semibold wrap-anywhere">{value}</dd>
            </div>
        ))}
    </dl>
);

export function Pack({ pack }: { pack: NonNullable<Check['pack']> }) {
    const words = TEXTS.pack;
    return (
        <div className="mt-4 rounded-md border border-line bg-white px-4 py-3">
            <p className="text-[22px] leading-tight font-semibold wrap-anywhere">{pack.brandName}</p>
            <p className="mb-3 wrap-anywhere">{pack.genericName} {pack.strength} {pack.dosageForm}</p>
            <Rows rows={[[words.batch, pack.batchNo], [words.expiry, dayOf(pack.expiryDate)], [words.maker, pack.manufacturer]]}/>
        </div>
    );
}
