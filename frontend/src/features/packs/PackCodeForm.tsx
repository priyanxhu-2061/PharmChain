import { Search } from 'lucide-react';
import { useState } from 'react';
import { readUnitCode } from '../../api/unitCode';
import { Field } from '../../components/Field';
import { useFormErrors } from '../../components/useFormErrors';

// Takes what is typed or scanned and gives only the code of the pack. The rest of a QR text, its
// signature included, stays in this field.
export function PackCodeForm({ button, startHere, onFound }: { button: string; startHere?: boolean; onFound: (code: string) => void }) {
    const [text, setText] = useState('');
    const { form, errors, check } = useFormErrors<'code'>();
    return (
        <form ref={form} noValidate className="grid max-w-[560px] gap-4" onSubmit={event => {
            event.preventDefault();
            const code = readUnitCode(text);
            if (check(code ? {} : { code: 'This is neither a pack code (26 letters and digits) nor the text of a MediShield QR code.' })) {
                onFound(code!);
            }
        }}>
            <Field label="Pack code, or the text of its QR code" hint="Type the 26 letters and digits beside the QR code, or use a hand scanner." error={errors.code}>
                {props => (
                    <input {...props} className={`${props.className} font-mono text-[14.5px]`} autoComplete="off" autoCapitalize="characters" spellCheck={false} autoFocus={startHere}
                        value={text} onChange={event => setText(event.target.value)}/>
                )}
            </Field>
            <button className="btn justify-self-start"><Search size={20} aria-hidden/>{button}</button>
        </form>
    );
}
