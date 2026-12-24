import { useEffect, useRef, useState } from 'react';

// An object of its own for each check, so that a field can tell a new error from the one it has
// taken away, even if the words are the same.
export interface FieldError {
    text: string;
}

// What is wrong with the fields of a form, by field. The first wrong field gets the focus, so that
// its message is read out. Use with <form ref={form} noValidate>.
export function useFormErrors<Field extends string>() {
    const form = useRef<HTMLFormElement>(null);
    const [errors, setErrors] = useState<Partial<Record<Field, FieldError>>>({});
    useEffect(() => {
        if (Object.keys(errors).length) {
            form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
        }
    }, [errors]);
    return {
        form,
        errors,
        // True if nothing was found.
        check(found: Partial<Record<Field, string>>) {
            const wrong = Object.entries(found).filter((entry): entry is [Field, string] => !!entry[1]);
            setErrors(Object.fromEntries(wrong.map(([name, text]) => [name, { text }])) as Partial<Record<Field, FieldError>>);
            return wrong.length === 0;
        },
    };
}
