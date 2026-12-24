import { type FormEvent, useRef, useState } from 'react';
import { sentence } from '../api/errors';
import { Dialog } from '../components/Dialog';
import { Field } from '../components/Field';
import { Notice } from '../components/Notice';
import { PageTitle } from '../components/PageTitle';
import type { SignIn } from './useSession';

// A <dialog> puts the focus on the element with this attribute. React's autoFocus does not set it.
const startHere = (input: HTMLInputElement | null) => input?.setAttribute('autofocus', '');

function SignInForm({ email: known = '', signIn }: { email?: string; signIn: SignIn }) {
    const [email, setEmail] = useState(known);
    const [password, setPassword] = useState('');
    const [checked, setChecked] = useState(false);
    const [sending, setSending] = useState(false);
    const [error, setError] = useState<unknown>(null);
    const busy = useRef(false);

    async function submit(event: FormEvent) {
        event.preventDefault();
        setChecked(true);
        // The ref, because a second Enter can come before the button is drawn as disabled.
        if (!email.trim() || !password || busy.current) {
            return;
        }
        busy.current = true;
        setSending(true);
        setError(null);
        try {
            await signIn(email.trim(), password);
        } catch (failure) {
            setError(failure);
        } finally {
            busy.current = false;
            setSending(false);
        }
    }

    return (
        <form onSubmit={submit} noValidate className="grid gap-4">
            {error !== null && <Notice tone="error" title="Not signed in">{sentence(error)}</Notice>}
            <Field label="Email address" error={checked && !email.trim() && 'Enter your email address.'}>
                {props => <input {...props} type="email" autoComplete="username" autoFocus={!known}
                    value={email} onChange={event => setEmail(event.target.value)}/>}
            </Field>
            <Field label="Password" error={checked && !password && 'Enter your password.'}>
                {props => <input {...props} type="password" autoComplete="current-password" ref={known ? startHere : undefined}
                    value={password} onChange={event => setPassword(event.target.value)}/>}
            </Field>
            <button className="btn mt-1" disabled={sending}>{sending ? 'Signing in' : 'Sign in'}</button>
        </form>
    );
}

export function SignInPage({ signIn, signOutUnconfirmed }: { signIn: SignIn; signOutUnconfirmed: boolean }) {
    return (
        <main className="mx-auto max-w-[400px] px-4 pt-10 pb-10 sm:pt-24">
            <p className="mb-6 text-[21px] font-semibold">MediShield</p>
            {signOutUnconfirmed && (
                <div className="mb-4">
                    <Notice tone="warning" title="The server did not confirm the sign-out">
                        On a shared computer, reload this page. If you are signed in again, sign out once more.
                    </Notice>
                </div>
            )}
            <div className="border border-line bg-white p-6">
                <PageTitle title="Sign in"/>
                <SignInForm signIn={signIn}/>
            </div>
        </main>
    );
}

export function SignInWindow({ email, signIn }: { email: string; signIn: SignIn }) {
    return (
        <Dialog title="Your session has ended">
            <p className="mb-4">Sign in again to go on. The page behind this window stays as it is. If another person signs in, it is closed.</p>
            <SignInForm email={email} signIn={signIn}/>
        </Dialog>
    );
}
