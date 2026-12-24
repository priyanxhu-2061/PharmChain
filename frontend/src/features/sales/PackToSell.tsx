import { type ReactNode, useEffect, useLayoutEffect, useState } from 'react';
import { sentence } from '../../api/errors';
import { useReading } from '../../api/reading';
import { canSendAgain, type Write } from '../../api/useWrite';
import { isBusy } from '../../components/decisions';
import { Details } from '../../components/Details';
import { Loading } from '../../components/Loading';
import { Notice } from '../../components/Notice';
import { useFocusWhenLost } from '../../components/useFocusWhenLost';
import { WriteResult } from '../../components/WriteResult';
import { type Pack, PackState } from '../packs/PackState';
import { whyNotSold } from './whyNotSold';

const NOT_HERE = 'This pack is not in the stock of your organisation. Check the code. If the pack came with a shipment, accept the shipment first.';

// True once something was typed or scanned outside a field: it goes nowhere, and the user should know.
// Only that it happened is kept, not what it was.
function useScannedInVain() {
    const [scanned, setScanned] = useState(false);
    useEffect(() => {
        const notice = ({ key, ctrlKey, altKey, metaKey, target }: KeyboardEvent) => {
            const typing = target instanceof Element && target.closest('input, textarea, select, dialog');
            if (/^[a-z0-9]$/i.test(key) && !ctrlKey && !altKey && !metaKey && !typing) {
                setScanned(true);
            }
        };
        document.addEventListener('keydown', notice);
        return () => document.removeEventListener('keydown', notice);
    }, []);
    return scanned;
}

// The question before a sale, and what became of it unless the pack was sold. "onOther": the user is
// done with this pack.
export function PackToSell({ code, write, onSell, onOther }: { code: string; write: Write<unknown>; onSell: () => void; onOther: () => void }) {
    // Not kept: a pack that is scanned again later is shown as it is then.
    const { value, error, isFetching, reading } = useReading<Pack[]>(code, ['/units', 'one', code], `/units?unit_code=${code}`, { gcTime: 0 });
    const pack = value?.find(({ unitCode }) => unitCode === code);
    const reason = value && (pack ? whyNotSold(pack) : NOT_HERE);
    const { state } = write;
    const busy = isBusy(write);
    const offered = state === 'sending' || (!busy && reading.fresh && !!pack && !reason);

    const scanned = useScannedInVain();
    // The session had ended, so nothing was done. What the pack is now says all there is to say.
    const outdated = !!reason && state === 'refused' && canSendAgain(write.error);

    // On the question and not on "Sell": a scanner ends with Enter, and scanning twice must not sell.
    const place = useFocusWhenLost(offered);
    useLayoutEffect(() => place.current?.focus(), [place]);

    const rows: [string, ReactNode][] = [['Pack', <span className="font-mono text-[14.5px]">{code}</span>]];
    if (pack) {
        rows.push(['State', <PackState pack={pack}/>], ['Medicine', pack.brandName], ['Batch', pack.batchNo], ['Expires', pack.expiryDate]);
    }
    return (
        <section aria-labelledby="pack-to-sell" className="grid max-w-[560px] gap-4">
            <div ref={place} tabIndex={-1} className="outline-none">
                <h2 id="pack-to-sell" className="text-[19px] font-semibold">Pack to sell</h2>
                {/* Always there, or a screen reader would not notice the words. */}
                <p role="status" className="font-medium text-warn-ink">{scanned && 'Finish this pack first.'}</p>
            </div>
            <Details rows={rows}/>
            {error && reading.failed && (
                <Notice tone="error" title="This pack could not be read" action={{ label: 'Try again', run: reading.again }}>{sentence(error)}</Notice>
            )}
            {!value && isFetching && <Loading/>}
            {/* Not twice, and not beside an outcome that is still open. */}
            {reason && !busy && !(state === 'refused' && sentence(write.error) === reason) && (
                <Notice tone="warning" title="This pack cannot be sold">{reason}</Notice>
            )}
            {/* "inForm": "Sell this pack" sends it again, as long as the pack can be sold. */}
            {!outdated && <WriteResult write={write} done="" inForm onNoted={onOther}/>}
            <div className="flex flex-wrap gap-3 empty:hidden">
                {offered && <button type="button" className="btn" disabled={busy} onClick={onSell}>{busy ? 'Selling' : 'Sell this pack'}</button>}
                {!busy && <button type="button" className="btn btn-secondary" onClick={onOther}>Another pack</button>}
            </div>
        </section>
    );
}
