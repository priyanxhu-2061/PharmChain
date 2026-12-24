import type { Schemas } from '../../api/client';
import { sentence } from '../../api/errors';
import { Field } from '../../components/Field';
import { Loading } from '../../components/Loading';
import { Notice } from '../../components/Notice';
import { remarkMistake } from '../../components/remark';
import { useFormErrors } from '../../components/useFormErrors';
import { useSession } from '../../session/useSession';
import { useOrganisations } from '../organisations/useOrganisations';
import { ROUTES } from './routes';

export type NewShipment = Schemas['ShipmentCreate'];
export const NO_RECEIVER = { toMsp: '', note: '' };

export function ShipForm({ form: values, unitCodes, onChange, sending, onSend }: {
    form: typeof NO_RECEIVER; unitCodes: string[]; onChange: (form: typeof NO_RECEIVER) => void; sending: boolean; onSend: () => void;
}) {
    const { user } = useSession();
    const { data, error, isFetching, refetch } = useOrganisations();
    const { form, errors, check } = useFormErrors<'toMsp' | 'note'>();
    const again = { label: 'Try again', run: () => void refetch() };
    if (!data) {
        return error && !isFetching
            ? <Notice tone="error" title="The receivers could not be read" action={again}>{sentence(error)}</Notice>
            : <Loading/>;
    }
    const { receiver, receiverName } = ROUTES[user.role]!;
    const possible = data.filter(({ role }) => role === receiver);
    const approved = possible.filter(({ ledgerStatus }) => ledgerStatus === 'APPROVED');
    if (!approved.length) {
        return possible.some(({ ledgerStatus }) => ledgerStatus === null)
            ? <Notice tone="error" title="The receivers could not be read from the ledger" action={again}>Nobody knows at the moment who is approved to receive packs.</Notice>
            : <p>No {receiverName} is approved by the regulator at the moment, so nobody can receive packs.</p>;
    }
    return (
        <form ref={form} noValidate className="grid gap-4" onSubmit={event => {
            event.preventDefault();
            const note = remarkMistake(values.note, false);
            if (check({ ...(!values.toMsp && { toMsp: 'Choose a receiver.' }), ...(note && { note }) })) {
                onSend();
            }
        }}>
            <Field label="Receiver" error={errors.toMsp}>
                {props => (
                    <select {...props} value={values.toMsp} onChange={event => onChange({ ...values, toMsp: event.target.value })}>
                        <option value="">Choose a receiver</option>
                        {approved.map(({ mspId, name }) => <option key={mspId} value={mspId}>{name}</option>)}
                    </select>
                )}
            </Field>
            <Field label="Note (optional)" hint="At most 500 characters. The receiver reads it." error={errors.note}>
                {props => <textarea {...props} rows={2} value={values.note} onChange={event => onChange({ ...values, note: event.target.value })}/>}
            </Field>
            <div>
                <p className="text-sm font-medium">Packs</p>
                {/* tabIndex lets the keyboard scroll it. */}
                <ul aria-label="Packs in this shipment" tabIndex={0} className="mt-1 max-h-[180px] overflow-y-auto border border-line px-3 py-2 font-mono text-[14.5px]">
                    {unitCodes.map(code => <li key={code}>{code}</li>)}
                </ul>
            </div>
            <button className="btn">{sending ? 'Shipping' : 'Ship'}</button>
        </form>
    );
}
