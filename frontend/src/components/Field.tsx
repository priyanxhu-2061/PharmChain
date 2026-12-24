import { type ReactNode, useId } from 'react';

export interface FieldProps {
    id: string;
    className: string;
    'aria-describedby': string | undefined;
    'aria-invalid': true | undefined;
}

// A label, a hint and an error, tied to one input, select or textarea:
// <Field label="Reason" error={error}>{props => <input {...props} .../>}</Field>
export function Field({ label, hint, error, children }: {
    label: string; hint?: string; error?: string | false; children: (props: FieldProps) => ReactNode;
}) {
    const id = useId();
    const described = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(' ');
    return (
        <div>
            <label htmlFor={id} className="text-sm font-medium">{label}</label>
            {hint && <p id={`${id}-hint`} className="text-sm text-quiet">{hint}</p>}
            {children({ id, className: 'input', 'aria-describedby': described || undefined, 'aria-invalid': error ? true : undefined })}
            {error && <p id={`${id}-error`} className="mt-1 text-sm font-medium text-bad">{error}</p>}
        </div>
    );
}
