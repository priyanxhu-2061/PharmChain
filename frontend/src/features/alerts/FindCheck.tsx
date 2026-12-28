import { useQuery } from '@tanstack/react-query';
import { Search } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { api, ApiError, type Schemas } from '../../api/client';
import { sentence } from '../../api/errors';
import { Field } from '../../components/Field';
import { Loading } from '../../components/Loading';
import { Notice } from '../../components/Notice';
import { useFormErrors } from '../../components/useFormErrors';
import { When } from '../../components/When';
import { toldTheBuyer } from './texts';

// REFERENCE_LENGTH and ALPHABET in backend/app/core/codes.py.
const REFERENCE = /^[2-9A-HJ-NP-Z]{8}$/;

// The API answers with the pack as the label names it. Its page is opened if there is one.
function Found({ reference }: { reference: string }) {
    const navigate = useNavigate();
    const { data, error, isFetching, refetch } = useQuery({
        queryKey: ['/checks', reference],
        queryFn: async ({ signal }) => (await api<Schemas['FoundCheckOut']>('GET', `/checks/${reference}`, { signal })).data,
        // Asked for again each time: the pack may have been registered since.
        gcTime: 0,
    });
    const known = data?.packKnown && data.unitCode;
    useEffect(() => {
        if (known) {
            void navigate(`/alerts/${encodeURIComponent(known)}`);
        }
    }, [known, navigate]);
    if (isFetching || known) {
        return <Loading/>;
    }
    if (error instanceof ApiError && error.code === 'NOT_FOUND') {
        return <Notice tone="warning" title="No check has this reference">Compare each letter and digit with what the buyer sees on the page of the check.</Notice>;
    }
    if (error || !data) {
        return <Notice tone="error" title="The check could not be looked up" action={{ label: 'Try again', run: () => void refetch() }}>{sentence(error)}</Notice>;
    }
    return (
        <Notice tone="warning" title="The pack of this check is not known to us">
            <p>The check was made on <When at={data.checkedAt}/>. The buyer was told: “{toldTheBuyer(data.result)}”.</p>
            <p>The label names the pack <code className="font-mono text-[14.5px]">{data.unitCode}</code>. We have no record of it, so there is no page to show.</p>
        </Notice>
    );
}

export function FindCheck() {
    const [text, setText] = useState('');
    const [asked, setAsked] = useState({ reference: '', times: 0 });
    const { form, errors, check } = useFormErrors<'reference'>();
    return (
        <div className="mb-6 grid max-w-[560px] gap-4">
            <form ref={form} noValidate role="search" onSubmit={event => {
                event.preventDefault();
                const reference = text.replace(/[\s-]/g, '').toUpperCase();
                const mistake = !reference ? 'Enter a reference.'
                    : REFERENCE.test(reference) ? undefined : 'A reference has 8 letters and digits, without 0, 1, I and O.';
                const right = check(mistake ? { reference: mistake } : {});
                // What was found for another one goes.
                setAsked({ reference: right ? reference : '', times: asked.times + 1 });
            }}>
                <Field label="Reference of a check" hint="A buyer can quote it. Example: K7QM-2XPA" error={errors.reference}>
                    {props => (
                        <div className="flex flex-wrap items-end gap-3">
                            <input {...props} className={`${props.className} min-w-0 flex-1 basis-[180px] font-mono`} autoComplete="off" autoCapitalize="characters" spellCheck={false}
                                value={text} onChange={event => setText(event.target.value)}/>
                            <button className="btn btn-secondary"><Search size={20} aria-hidden/>Find the check</button>
                        </div>
                    )}
                </Field>
            </form>
            {/* The key: looking for the same one again asks again. */}
            {asked.reference && <div aria-live="polite"><Found key={asked.times} reference={asked.reference}/></div>}
        </div>
    );
}
