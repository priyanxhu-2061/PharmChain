import { Link } from 'react-router';
import type { Schemas } from '../../api/client';
import { sentence } from '../../api/errors';
import { Field } from '../../components/Field';
import { Loading } from '../../components/Loading';
import { Notice } from '../../components/Notice';
import { useFormErrors } from '../../components/useFormErrors';
import { useSession } from '../../session/useSession';
import { useAllMedicines } from '../medicines/useAllMedicines';

type NewBatch = Schemas['BatchCreate'];
export const EMPTY: NewBatch = { medicineId: '', batchNo: '', manufactureDate: '', expiryDate: '' };

function mistakes({ medicineId, batchNo, manufactureDate, expiryDate }: NewBatch) {
    const found: Partial<Record<keyof NewBatch, string>> = {};
    if (!medicineId) {
        found.medicineId = 'Choose a medicine.';
    }
    if (!batchNo.trim()) {
        found.batchNo = 'Enter the batch number.';
    }
    // Empty also while a date is only half typed.
    if (!manufactureDate) {
        found.manufactureDate = 'Enter a whole date.';
    }
    if (!expiryDate) {
        found.expiryDate = 'Enter a whole date.';
    } else if (expiryDate <= manufactureDate) {
        // YYYY-MM-DD sorts in date order.
        found.expiryDate = 'The expiry date must be after the manufacture date.';
    }
    return found;
}

export function BatchForm({ form: values, onChange, sending, onSend }: {
    form: NewBatch; onChange: (form: NewBatch) => void; sending: boolean; onSend: () => void;
}) {
    const { user } = useSession();
    const { data, error, refetch } = useAllMedicines();
    const { form, errors, check } = useFormErrors<keyof NewBatch>();
    if (!data) {
        return error
            ? <Notice tone="error" title="The medicines could not be read" action={{ label: 'Try again', run: () => void refetch() }}>{sentence(error)}</Notice>
            : <Loading/>;
    }
    // The API lists everyone's, and refuses a batch of another's medicine.
    const own = data.filter(({ manufacturerMsp }) => manufacturerMsp === user.mspId);
    if (!own.length) {
        return <p>You have no medicines yet. <Link to="/medicines" className="font-medium text-action-dark underline">Add one first.</Link></p>;
    }
    const change = (name: keyof NewBatch) => (event: { target: { value: string } }) => onChange({ ...values, [name]: event.target.value });
    const date = (name: 'manufactureDate' | 'expiryDate', label: string) => (
        <Field label={label} error={errors[name]}>
            {/* Without a limit the browser takes years of six digits. */}
            {props => <input {...props} type="date" max="9999-12-31" value={values[name]} onChange={change(name)}/>}
        </Field>
    );
    return (
        <form ref={form} noValidate className="grid gap-4" onSubmit={event => {
            event.preventDefault();
            if (check(mistakes(values))) {
                onSend();
            }
        }}>
            <Field label="Medicine" error={errors.medicineId}>
                {props => (
                    <select {...props} value={values.medicineId} onChange={change('medicineId')}>
                        <option value="">Choose a medicine</option>
                        {own.map(({ id, code, brandName, strength }) => <option key={id} value={id}>{`${brandName}, ${strength} (${code})`}</option>)}
                    </select>
                )}
            </Field>
            <Field label="Batch number" error={errors.batchNo}>
                {props => <input {...props} maxLength={64} autoComplete="off" value={values.batchNo} onChange={change('batchNo')}/>}
            </Field>
            {date('manufactureDate', 'Manufacture date')}
            {date('expiryDate', 'Expiry date')}
            <button className="btn" disabled={sending}>{sending ? 'Registering' : 'Register'}</button>
        </form>
    );
}
