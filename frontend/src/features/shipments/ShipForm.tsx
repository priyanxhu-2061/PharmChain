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

export function ShipForm({ form: values, unitCodes, onChange, onRemove, sending, onSend }: {
    form: typeof NO_RECEIVER; unitCodes: string[]; onChange: (form: typeof NO_RECEIVER) => void; onRemove: (code: string) => void; sending: boolean; onSend: () => void;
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
    const names = (some: typeof possible) => some.map(({ name }) => name).join(', ');
    const refused = possible.filter(({ ledgerStatus }) => ledgerStatus !== null && ledgerStatus !== 'APPROVED');
    // The API does not say which of the two reasons it is.
    const unknown = possible.filter(({ ledgerStatus }) => ledgerStatus === null);
    const leftOut = (
        <>
            {refused.length > 0 && <p className="text-sm text-quiet">Not offered, because not approved by the regulator: {names(refused)}.</p>}
            {unknown.length > 0 && (
                <Notice tone="warning" title={`Not known whether approved: ${names(unknown)}`} action={again}>
                    The ledger did not answer, or has no record of this. Until it is known, no packs can be sent there.
                </Notice>
            )}
        </>
    );
    if (!approved.length) {
        return <div className="grid gap-3"><p>There is no {receiverName} to choose at the moment.</p>{leftOut}</div>;
    }
    // One chosen before may have lost its approval since. Only what the field shows may be sent.
    const toMsp = approved.some(({ mspId }) => mspId === values.toMsp) ? values.toMsp : '';
    return (
        <form ref={form} noValidate className="grid gap-4" onSubmit={event => {
            event.preventDefault();
            const note = remarkMistake(values.note, false);
            if (check({ ...(!toMsp && { toMsp: 'Choose a receiver.' }), ...(note && { note }) })) {
                onSend();
            }
        }}>
            <Field label="Receiver" error={errors.toMsp}>
                {props => (
                    <select {...props} value={toMsp} onChange={event => onChange({ ...values, toMsp: event.target.value })}>
                        <option value="">Choose a receiver</option>
                        {approved.map(({ mspId, name }) => <option key={mspId} value={mspId}>{name}</option>)}
                    </select>
                )}
            </Field>
            {leftOut}
            <Field label="Note (optional)" hint="At most 500 characters. The receiver reads it." error={errors.note}>
                {props => <textarea {...props} rows={2} value={values.note} onChange={event => onChange({ ...values, note: event.target.value })}/>}
            </Field>
            <div>
                <p className="text-sm font-medium">Packs</p>
                {/* tabIndex lets the keyboard scroll it. */}
                <ul aria-label="Packs in this shipment" tabIndex={0} className="mt-1 max-h-[200px] overflow-y-auto border border-line pl-3">
                    {unitCodes.map(code => (
                        <li key={code} className="flex items-center justify-between gap-2">
                            <span className="font-mono text-[13px] sm:text-[14.5px]">{code}</span>
                            <button type="button" aria-label={`Remove pack ${code}`} className="min-h-11 cursor-pointer px-3 text-sm font-medium text-action-dark underline disabled:cursor-not-allowed disabled:text-quiet"
                                onClick={event => {
                                    // The second click of a double click lands on the next pack, which has moved up.
                                    // From the third on they are meant: the browser counts steady quick clicks too.
                                    if (event.detail === 2) {
                                        return;
                                    }
                                    // This button goes with its pack, so the focus moves to a neighbour first.
                                    const row = event.currentTarget.closest('li')!;
                                    (row.nextElementSibling ?? row.previousElementSibling)?.querySelector('button')?.focus();
                                    onRemove(code);
                                }}>
                                Remove
                            </button>
                        </li>
                    ))}
                </ul>
            </div>
            <button className="btn">{sending ? 'Shipping' : 'Ship'}</button>
        </form>
    );
}
