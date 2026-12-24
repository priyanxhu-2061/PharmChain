import { useEffect, useRef } from 'react';

// For <div ref={...} tabIndex={-1}>. A button that goes away takes the keyboard's focus with it. When
// that has happened by the time "changed" is another, the focus comes here.
export function useFocusWhenLost(changed: unknown) {
    const place = useRef<HTMLDivElement>(null);
    const before = useRef(changed);
    useEffect(() => {
        if (before.current !== changed && document.activeElement === document.body) {
            place.current?.focus({ preventScroll: true });
        }
        before.current = changed;
    }, [changed]);
    return place;
}
