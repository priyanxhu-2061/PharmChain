import { useLayoutEffect, useRef } from 'react';
import { MOST_PACKS } from '../shipments/routes';

// The checkbox above those of the rows: ticked, empty or mixed. "here": the packs of this page that
// it is about. "fullId": the words about the limit.
export function SelectAll({ here, selected, onChange, fixed, fullId }: {
    here: string[]; selected: string[]; onChange: (selected: string[]) => void; fixed: boolean; fullId: string;
}) {
    const box = useRef<HTMLInputElement>(null);
    const missing = here.filter(code => !selected.includes(code));
    const all = here.length > 0 && !missing.length;
    const none = missing.length === here.length;
    const full = selected.length >= MOST_PACKS;
    // Each time: a click takes the mixed state away by itself, and HTML has no attribute for it.
    useLayoutEffect(() => {
        box.current!.indeterminate = !all && !none;
    });
    return (
        <label className="-m-3 grid size-11 cursor-pointer place-items-center has-disabled:cursor-not-allowed">
            <input ref={box} type="checkbox" className="size-5 accent-action" aria-label="Select all on this page" checked={all}
                aria-describedby={full && !all ? fullId : undefined}
                disabled={fixed || !here.length || (none && full)}
                // Adds as many as fit. If none fits, or none is missing, it takes those of this page out.
                onChange={() => onChange(missing.length && !full
                    ? [...selected, ...missing].slice(0, MOST_PACKS)
                    : selected.filter(code => !here.includes(code)))}/>
        </label>
    );
}
