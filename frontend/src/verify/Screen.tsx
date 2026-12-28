import type { ReactNode } from 'react';
import { TEXTS } from './texts';

// One screen of the page. Its heading takes the focus when it opens (VerifyApp), so it needs a
// tabIndex, and no ring, because nothing can be done with it.
export const Heading = ({ children, className = '' }: { children: string; className?: string }) => (
    <>
        <title>{`${children} - ${TEXTS.product}`}</title>
        <h1 tabIndex={-1} className={`text-[28px] leading-tight font-semibold wrap-anywhere outline-none ${className}`}>{children}</h1>
    </>
);

export const Screen = ({ title, children }: { title: string; children: ReactNode }) => (
    <><Heading className="mb-4">{title}</Heading>{children}</>
);
