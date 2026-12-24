import { Link } from 'react-router';
import type { Schemas } from '../../api/client';
import { When } from '../../components/When';
import { useSession } from '../../session/useSession';
import { useOrganisationName } from '../organisations/useOrganisations';
import { PackStatus } from './PackState';

type Entry = Schemas['HistoryEntryOut'];

// What the ledger holds of a pack, one step for each change, in the order of the API: oldest first.
export function PackSteps({ entries }: { entries: Entry[] }) {
    const { user } = useSession();
    const nameOf = useOrganisationName();
    // The API shows a shipment to its two parties and the regulator. The sender holds the packs
    // while they travel; who holds them in the next step was the receiver, if they were accepted.
    const maySee = (at: number) => user.role === 'REGULATOR'
        || entries[at].ownerMsp === user.mspId || entries[at + 1]?.ownerMsp === user.mspId;
    const cameBack = (at: number) => entries[at - 1]?.status === 'IN_TRANSIT' && entries[at - 1].ownerMsp === entries[at].ownerMsp;
    return (
        <ol aria-label="Steps, oldest first" className="border border-line bg-white">
            {entries.map(({ txId, timestamp, status, ownerMsp, shipmentId }, at) => (
                <li key={txId + at} className="grid gap-x-4 gap-y-1 border-b border-line-soft px-4 py-3 last:border-0 sm:grid-cols-[170px_1fr_auto] sm:items-baseline">
                    <PackStatus status={status}/>
                    <div className="min-w-0 wrap-anywhere">
                        <p>Held by {nameOf(ownerMsp)}</p>
                        {cameBack(at) && <p className="text-sm text-quiet">The pack came back, because its shipment was rejected or cancelled.</p>}
                        {shipmentId && maySee(at) && (
                            <Link to={`/shipments/${shipmentId}`} className="inline-block py-[11px] font-medium text-action-dark underline sm:py-0">Shipment {shipmentId.slice(0, 8)}</Link>
                        )}
                    </div>
                    <span className="text-sm text-quiet"><When at={timestamp}/></span>
                </li>
            ))}
        </ol>
    );
}
