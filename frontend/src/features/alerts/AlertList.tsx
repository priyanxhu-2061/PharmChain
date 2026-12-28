import type { Schemas } from '../../api/client';
import { When } from '../../components/When';
import { Severity } from './Severity';
import { sentenceFor, shortFor } from './texts';

// Why a pack is or was listed, one sentence for each rule, in the order of the API.
export function AlertList({ label, alerts }: { label: string; alerts: Schemas['AlertOut'][] }) {
    return (
        <ul aria-label={label} className="border border-line bg-white">
            {alerts.map(({ rule, severity, evidence, firstSeenAt, lastSeenAt }) => (
                <li key={rule} className="grid gap-x-4 gap-y-1 border-b border-line-soft px-4 py-3 last:border-0 sm:grid-cols-[90px_1fr]">
                    <div><Severity severity={severity}/></div>
                    <div className="min-w-0 wrap-anywhere">
                        <p className="font-medium">{shortFor(rule)}</p>
                        <p>{sentenceFor(rule, evidence)}</p>
                        <p className="text-sm text-quiet">
                            {firstSeenAt === lastSeenAt ? <>Seen <When at={lastSeenAt}/></> : <>First seen <When at={firstSeenAt}/>, last seen <When at={lastSeenAt}/></>}
                        </p>
                    </div>
                </li>
            ))}
        </ul>
    );
}
