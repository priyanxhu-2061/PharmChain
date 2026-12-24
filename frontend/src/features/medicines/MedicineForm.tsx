import type { Schemas } from '../../api/client';
import { Field } from '../../components/Field';
import { useFormErrors } from '../../components/useFormErrors';

type NewMedicine = Schemas['MedicineCreate'];
export const EMPTY: NewMedicine = { code: '', brandName: '', genericName: '', strength: '', dosageForm: '' };

// The limits of backend/app/schemas/catalogue.py.
const FIELDS: { name: keyof NewMedicine; label: string; hint?: string; limit: number; missing: string }[] = [
    { name: 'code', label: 'Code', hint: 'Your own code. It cannot be changed or used again.', limit: 64, missing: 'Enter a code.' },
    { name: 'brandName', label: 'Brand name', limit: 200, missing: 'Enter the brand name.' },
    { name: 'genericName', label: 'Generic name', limit: 200, missing: 'Enter the generic name.' },
    { name: 'strength', label: 'Strength', hint: 'For example 500 mg', limit: 64, missing: 'Enter the strength.' },
    { name: 'dosageForm', label: 'Dosage form', hint: 'For example tablet', limit: 64, missing: 'Enter the dosage form.' },
];

export function MedicineForm({ form: values, onChange, sending, onSend }: {
    form: NewMedicine; onChange: (form: NewMedicine) => void; sending: boolean; onSend: () => void;
}) {
    const { form, errors, check } = useFormErrors<keyof NewMedicine>();
    return (
        <form ref={form} noValidate className="grid gap-4" onSubmit={event => {
            event.preventDefault();
            const missing = FIELDS.filter(({ name }) => !values[name].trim());
            if (check(Object.fromEntries(missing.map(({ name, missing }) => [name, missing])))) {
                onSend();
            }
        }}>
            {FIELDS.map(({ name, label, hint, limit }) => (
                <Field key={name} label={label} hint={hint} error={errors[name]}>
                    {props => <input {...props} value={values[name]} maxLength={limit} autoComplete="off"
                        onChange={event => onChange({ ...values, [name]: event.target.value })}/>}
                </Field>
            ))}
            <button className="btn" disabled={sending}>{sending ? 'Adding' : 'Add'}</button>
        </form>
    );
}
