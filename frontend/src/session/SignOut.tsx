import { useEffect, useRef } from 'react';
import { useSession } from './useSession';

// The address /sign-out. The menu goes here instead of signing out at once, so that a page that
// warns before it is left (useBlocker), such as unprinted labels, can do so.
export function SignOut() {
    const { signOut } = useSession();
    const asked = useRef(false);
    useEffect(() => {
        if (!asked.current) {
            asked.current = true;
            signOut();
        }
    }, [signOut]);
    return null;
}
