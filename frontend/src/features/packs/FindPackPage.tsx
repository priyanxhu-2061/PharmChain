import { Search } from 'lucide-react';
import { useState } from 'react';
import { useNavigate } from 'react-router';
import { readUnitCode } from '../../api/unitCode';
import { Field } from '../../components/Field';
import { PageTitle } from '../../components/PageTitle';
import { useFormErrors } from '../../components/useFormErrors';

export function FindPackPage() {
    const navigate = useNavigate();
    const [text, setText] = useState('');
    const { form, errors, check } = useFormErrors<'code'>();
    return (
        <>
            <PageTitle title="Pack history"/>
            <form ref={form} noValidate className="grid max-w-[560px] gap-4" onSubmit={event => {
                event.preventDefault();
                const code = readUnitCode(text);
                if (check(code ? {} : { code: 'This is neither a pack code (26 letters and digits) nor the text of a MediShield QR code.' })) {
                    // Only the code: an address is kept in the browser's history and in server logs.
                    void navigate(`/packs/${code}`);
                }
            }}>
                <Field label="Pack code, or the text of its QR code" hint="Type the 26 letters and digits below the QR code, or use a hand scanner." error={errors.code}>
                    {props => (
                        <input {...props} className={`${props.className} font-mono text-[14.5px]`} autoComplete="off" autoCapitalize="characters" spellCheck={false}
                            value={text} onChange={event => setText(event.target.value)}/>
                    )}
                </Field>
                <button className="btn justify-self-start"><Search size={20} aria-hidden/>Show history</button>
            </form>
        </>
    );
}
