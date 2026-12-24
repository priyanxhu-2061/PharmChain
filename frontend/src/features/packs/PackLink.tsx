import { Link } from 'react-router';

// The code of a pack, whole and in one piece so that it can be copied. It leads to its history.
export const PackLink = ({ code }: { code: string }) => (
    <Link to={`/packs/${code}`} className="inline-block py-[11px] font-mono text-[14.5px] text-action-dark underline sm:py-0">{code}</Link>
);
