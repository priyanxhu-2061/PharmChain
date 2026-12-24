import { Notice } from '../../components/Notice';
import { RowAction } from '../../components/RowAction';

// Every change that the ledger has not confirmed, and what the user can do if it stays like that.
export function StillWaiting({ changes, busy, onLookAgain, onAskAgain }: {
    changes: { id: string; name: string; wanted: string }[]; busy: boolean; onLookAgain: () => void; onAskAgain: (id: string) => void;
}) {
    if (!changes.length) {
        return null;
    }
    return (
        <div className="mb-5">
            <Notice tone="waiting" title="Waiting for ledger" action={{ label: 'Look again', run: onLookAgain }}>
                <p>The ledger has not confirmed this yet. If it stays like this, ask again: you are told what became of your request, and it is not done twice.</p>
                <ul className="mt-2 grid gap-2">
                    {changes.map(({ id, name, wanted }) => (
                        <li key={id} className="flex flex-wrap items-center gap-x-4 gap-y-1">
                            <span><span className="font-medium">{name}</span>: {wanted === 'APPROVED' ? 'to be approved' : 'to be suspended'}</span>
                            <RowAction label="Ask again" name={`Ask again: ${name}`} ready={!busy} onClick={() => onAskAgain(id)}/>
                        </li>
                    ))}
                </ul>
            </Notice>
        </div>
    );
}
