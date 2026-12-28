import { Link } from 'react-router';

// The code of a pack, whole and in one piece so that it can be copied. It leads to its history, or to
// the page of its checks.
export const PackLink = ({ code, to = 'packs' }: { code: string; to?: 'packs' | 'alerts' }) => (
    <Link to={`/${to}/${code}`} className="inline-block py-[11px] font-mono text-[14.5px] text-action-dark underline sm:py-0">{code}</Link>
);
