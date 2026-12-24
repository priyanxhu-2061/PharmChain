import { useQuery } from '@tanstack/react-query';
import { Search } from 'lucide-react';
import { useState } from 'react';
import { api } from '../../api/client';
import { sentence } from '../../api/errors';
import { Field } from '../../components/Field';
import { Loading } from '../../components/Loading';
import { Notice } from '../../components/Notice';
import { useFormErrors } from '../../components/useFormErrors';
import type { Batch } from '../batches/BatchState';
import { whyNoRecall } from './whyNoRecall';

// Enough to find one batch. For more, the user writes more of its number.
const MOST = 20;

function Found({ number, onChoose }: { number: string; onChoose: (id: string) => void }) {
    const { data, error, isFetching, refetch } = useQuery({
        queryKey: ['/batches', 'to recall', number],
        // One more than is shown, only to know whether there are more.
        queryFn: async ({ signal }) => (await api<Batch[]>('GET', `/batches?${new URLSearchParams({ batchNo: number, limit: String(MOST + 1) })}`, { signal })).data,
    });
    if (error && !isFetching) {
        return <Notice tone="error" title="The batches could not be read" action={{ label: 'Try again', run: () => void refetch() }}>{sentence(error)}</Notice>;
    }
    if (!data) {
        return <Loading/>;
    }
    return (
        <div aria-live="polite">
            {!data.length && <p>No batch has this number.</p>}
            <ul aria-label="Batches found" className="border-line not-empty:border">
                {data.slice(0, MOST).map(batch => {
                    const reason = whyNoRecall(batch);
                    return (
                        <li key={batch.id} className="flex items-center justify-between gap-3 border-b border-line-soft px-3 py-2 last:border-0">
                            <div className="min-w-0 wrap-anywhere">
                                <p className="font-medium">{batch.batchNo}</p>
                                <p className="text-sm text-quiet">{batch.brandName}, expires {batch.expiryDate}</p>
                                {reason && <p className="text-sm">{reason}</p>}
                            </div>
                            {!reason && <button type="button" className="btn btn-secondary shrink-0" aria-label={`Choose batch ${batch.batchNo}`} onClick={() => onChoose(batch.id)}>Choose</button>}
                        </li>
                    );
                })}
            </ul>
            {data.length > MOST && <p className="mt-2">More batches fit. Write more of the number.</p>}
        </div>
    );
}

export function BatchSearch({ onChoose }: { onChoose: (id: string) => void }) {
    const [text, setText] = useState('');
    const [asked, setAsked] = useState({ number: '', times: 0 });
    const { form, errors, check } = useFormErrors<'number'>();
    return (
        <div className="grid gap-4">
            <form ref={form} noValidate role="search" className="grid gap-3" onSubmit={event => {
                event.preventDefault();
                if (check(text.trim() ? {} : { number: 'Enter a batch number, or a part of it.' })) {
                    setAsked({ number: text.trim(), times: asked.times + 1 });
                }
            }}>
                <Field label="Batch number, or a part of it" error={errors.number}>
                    {props => <input {...props} type="search" maxLength={64} autoComplete="off" value={text} onChange={event => setText(event.target.value)}/>}
                </Field>
                <button className="btn btn-secondary justify-self-start"><Search size={20} aria-hidden/>Search</button>
            </form>
            {/* The key: searching for the same text again reads again. */}
            {asked.number && <Found key={asked.times} number={asked.number} onChoose={onChoose}/>}
        </div>
    );
}
