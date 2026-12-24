import { useEffect, useRef, useState } from 'react';

// What is wrong with the fields of a form, by field. The first wrong field gets the focus, so that
// its message is read out. Use with <form ref={form} noValidate>.
export function useFormErrors<Field extends string>() {
    const form = useRef<HTMLFormElement>(null);
    const [errors, setErrors] = useState<Partial<Record<Field, string>>>({});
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
            setErrors(found);
            return Object.keys(found).length === 0;
        },
    };
}
