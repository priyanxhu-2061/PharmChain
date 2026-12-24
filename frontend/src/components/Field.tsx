import { type ReactNode, useId, useState } from 'react';
import type { FieldError } from './useFormErrors';

export interface FieldProps {
    id: string;
    className: string;
    'aria-describedby': string | undefined;
    'aria-invalid': true | undefined;
}

// A label, a hint and an error, tied to one input, select or textarea:
// <Field label="Reason" error={error}>{props => <input {...props} .../>}</Field>
// An error of useFormErrors goes as soon as the field is changed. A text is shown as long as it is given.
export function Field({ label, hint, error, children }: {
    label: string; hint?: string; error?: FieldError | string | false; children: (props: FieldProps) => ReactNode;
}) {
    const id = useId();
    const [answered, setAnswered] = useState<FieldError>();
    const text = typeof error === 'object' ? error !== answered && error.text : error;
    const described = [hint && `${id}-hint`, text && `${id}-error`].filter(Boolean).join(' ');
    return (
        <div onChange={() => typeof error === 'object' && setAnswered(error)}>
            <label htmlFor={id} className="text-sm font-medium">{label}</label>
            {hint && <p id={`${id}-hint`} className="text-sm text-quiet">{hint}</p>}
            {children({ id, className: 'input', 'aria-describedby': described || undefined, 'aria-invalid': text ? true : undefined })}
            {text && <p id={`${id}-error`} className="mt-1 text-sm font-medium text-bad">{text}</p>}
        </div>
    );
}
