import { createContext, useContext } from 'react';
import type { Schemas } from '../api/client';

export type Role = 'REGULATOR' | 'MANUFACTURER' | 'DISTRIBUTOR' | 'PHARMACY';
export const ROLE_NAMES: Record<Role, string> = {
    REGULATOR: 'Regulator', MANUFACTURER: 'Manufacturer', DISTRIBUTOR: 'Distributor', PHARMACY: 'Pharmacy',
};
export type SessionUser = Omit<Schemas['UserOut'], 'role'> & { role: Role };
export type SignIn = (email: string, password: string) => Promise<void>;

export interface Session {
    user: SessionUser;
    signIn: SignIn;
    signOut(): void;
}

export const SessionContext = createContext<Session | null>(null);

// For everything inside the shell, where someone is always signed in.
export function useSession(): Session {
    const session = useContext(SessionContext);
    if (!session) {
        throw new Error('useSession needs a SessionProvider with a signed-in user');
    }
    return session;
}
