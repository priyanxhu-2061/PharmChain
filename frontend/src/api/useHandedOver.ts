import { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router';

// What the link that led here handed over in the router's state, such as the code of a pack: not in
// the address, which is copied, and kept in lists. It is used once, so that a reload or "back" does
// not bring it again. Gives null when the page was opened in another way.
export function useHandedOver(name: string): string | null {
    const { state, pathname, search } = useLocation();
    const navigate = useNavigate();
    const [value] = useState(() => typeof state?.[name] === 'string' ? state[name] as string : null);
    useEffect(() => {
        if (state) {
            void navigate({ pathname, search }, { replace: true, state: null });
        }
    }, [state, pathname, search, navigate]);
    return value;
}
