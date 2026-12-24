// A new password. While it is typed it is only in its field, and while it is sent, or the outcome is
// unclear, in "sent". It is in no state of React, and useWrite never sees it: that keeps the content
// of a request, and the function that sends it, until the request is settled.
import { type RefObject, useLayoutEffect, useRef, useState } from 'react';
import { canSendAgain, type Write } from '../../api/useWrite';
import { Field } from '../../components/Field';
import type { FieldError } from '../../components/useFormErrors';

export interface Secret {
    field: RefObject<HTMLInputElement | null>;
    // Needed to ask again.
    sent: RefObject<string>;
}

export function useSecret(): Secret {
    return { field: useRef<HTMLInputElement>(null), sent: useRef('') };
}

// Call it with the write that sends the password. Closing the window removes the field.
export function useForgetting({ field, sent }: Secret, { state, error }: Write<unknown>) {
    useLayoutEffect(() => {
        if (state === 'sending' || state === 'unknown') {
            return;
        }
        sent.current = '';
        // A session that ended in the middle of the form must not cost what was typed.
        if (field.current && !canSendAgain(error)) {
            field.current.value = '';
        }
    }, [field, sent, state, error]);
}

// Counted as the API does (NewPassword in backend/app/schemas/users.py).
export function passwordMistake(password: string): string | undefined {
    const { length } = [...password];
    return length < 12 ? 'Enter at least 12 characters.' : length > 128 ? 'Enter at most 128 characters.' : undefined;
}

export function PasswordField({ label, secret, error }: { label: string; secret: Secret; error?: FieldError }) {
    const [visible, setVisible] = useState(false);
    return (
        <Field label={label} hint="At least 12 characters. A sentence is easy to remember." error={error}>
            {props => (
                <div className="flex items-end gap-2">
                    <input {...props} ref={secret.field} type={visible ? 'text' : 'password'} autoComplete="new-password" autoCapitalize="off" spellCheck={false}/>
                    <button type="button" className="btn btn-secondary shrink-0" aria-label={visible ? 'Hide password' : 'Show password'} onClick={() => setVisible(!visible)}>{visible ? 'Hide' : 'Show'}</button>
                </div>
            )}
        </Field>
    );
}
