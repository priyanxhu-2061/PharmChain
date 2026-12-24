import type { ReactNode } from 'react';
import { NotAPage } from '../components/NotAPage';
import { type Role, useSession } from './useSession';

// Spares the user a page that could only show refusals. It protects nothing: the API does.
export function RequireRole({ roles, adminOnly, children }: { roles: Role[]; adminOnly?: boolean; children: ReactNode }) {
    const { user } = useSession();
    if (roles.includes(user.role) && (!adminOnly || user.isAdmin)) {
        return children;
    }
    return <NotAPage title="This page is not for your account">Your organisation or your account does not work with it.</NotAPage>;
}
