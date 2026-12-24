import { useEffect, useRef } from 'react';

// For <div ref={...} tabIndex={-1}>. A button that goes away takes the keyboard's focus with it.
// "there": what is on screen that can have the focus, falsy if nothing is. When it is gone, or another
// is there, and the focus is lost, it comes here. Not when the first one appears: nothing was lost.
export function useFocusWhenLost(there: unknown) {
    const place = useRef<HTMLDivElement>(null);
    const before = useRef(there);
    useEffect(() => {
        if (before.current && before.current !== there && document.activeElement === document.body) {
            place.current?.focus({ preventScroll: true });
        }
        before.current = there;
    }, [there]);
    return place;
}
