import { UserPlus } from 'lucide-react';
import { useState } from 'react';
import { api } from '../../api/client';
import { useRefreshAfter } from '../../api/useRefreshAfter';
import { useWrite } from '../../api/useWrite';
import { Field } from '../../components/Field';
import { useFormErrors } from '../../components/useFormErrors';
import { useWriteDialog, WriteDialog } from '../../components/WriteDialog';
import type { Member } from './actions';
import { PasswordField, passwordMistake, type Secret, useForgetting, useSecret } from './password';

const EMPTY = { email: '', isAdmin: false };
// As in backend/app/schemas/auth.py.
const EMAIL = /^[!-?A-~]+@[!-?A-~]+\.[!-?A-~]+$/;

function UserForm({ form: values, onChange, secret, sending, onSend }: {
    form: typeof EMPTY; onChange: (form: typeof EMPTY) => void; secret: Secret; sending: boolean; onSend: () => void;
}) {
    const { form, errors, check } = useFormErrors<'email' | 'password'>();
    return (
        <form ref={form} noValidate className="grid gap-4" onSubmit={event => {
            event.preventDefault();
            const password = passwordMistake(secret.field.current!.value);
            if (check({ ...(!EMAIL.test(values.email.trim()) && { email: 'Enter an email address, such as name@example.org.' }), ...(password && { password }) })) {
                onSend();
            }
        }}>
            <Field label="Email address" error={errors.email}>
                {props => <input {...props} type="email" maxLength={254} autoComplete="off" value={values.email} onChange={event => onChange({ ...values, email: event.target.value })}/>}
            </Field>
            <PasswordField label="Password" secret={secret} error={errors.password}/>
            <label className="flex min-h-11 cursor-pointer items-center gap-3">
                <input type="checkbox" className="size-5 shrink-0 accent-action" checked={values.isAdmin} onChange={event => onChange({ ...values, isAdmin: event.target.checked })}/>
                <span>Admin: can add and change users</span>
            </label>
            <p>The new user belongs to your organisation. Give them the password yourself: it is not shown again.</p>
            <button className="btn">{sending ? 'Adding' : 'Add'}</button>
        </form>
    );
}

// The API takes this write without a key. The email address, which exists only once, stands in for it.
export function useAddUser() {
    const [form, setForm] = useState(EMPTY);
    const secret = useSecret();
    const content = { email: form.email.trim(), isAdmin: form.isAdmin };
    const write = useWrite<Member>(() => api('POST', '/users', { body: { ...content, password: secret.sent.current } }));
    useRefreshAfter(write);
    useForgetting(secret, write);
    const dialog = useWriteDialog(write, () => setForm(EMPTY));
    function send() {
        secret.sent.current = secret.field.current!.value;
        // Without the password: see password.tsx.
        write.submit(content, content.email.toLowerCase());
    }
    return {
        write,
        button: <button type="button" className="btn" onClick={dialog.show}><UserPlus size={20} aria-hidden/>Add user</button>,
        dialog: (
            <WriteDialog title="Add user" write={write} dialog={dialog} done="The user is added." about={write.state === 'committed' ? undefined : content.email}>
                <UserForm form={form} onChange={setForm} secret={secret} sending={write.state === 'sending'} onSend={send}/>
            </WriteDialog>
        ),
    };
}
