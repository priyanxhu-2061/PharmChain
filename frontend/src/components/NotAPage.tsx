import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { PageTitle } from './PageTitle';

export function NotAPage({ title, children }: { title: string; children: ReactNode }) {
    return (
        <>
            <PageTitle title={title}/>
            <p className="mb-6">{children}</p>
            <Link to="/" className="btn">Go to your first page</Link>
        </>
    );
}
